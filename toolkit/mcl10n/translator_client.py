"""Reusable LLM batch translator client (OpenAI-compatible / Gemini / Ollama) with glossary enforcement."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any

from .glossary import Glossary
from .validator import validate_translation_pair


def build_system_prompt(glossary_block: str, *, context_hint: str = "Minecraft 模组语言文件") -> str:
    return (
        "你是专业的 Minecraft 整合包与桌游/RPG 简体中文本地化译者。\n"
        f"当前翻译对象：{context_hint}\n"
        "严格要求：\n"
        "1. 必须输出自然流畅、地道准确的简体中文，禁止机翻腔、禁止繁体字。\n"
        "2. 100% 保留所有占位符与控制符（%s, %d, %.1f, %1$s, %%, {...}, §x, &x, \\n, Patchouli $(...)）。\n"
        "3. 严格保持输入 JSON 的全部 key 不变，只翻译对应的英文 value。\n"
        "4. 只返回一个合法 JSON 对象，不要包含 Markdown 代码块之外的多余说明。\n"
        + ("\n" + glossary_block if glossary_block else "")
    )


def _extract_json_object(text: str) -> dict[str, Any]:
    s = text.strip()
    if s.startswith("```"):
        lines = s.splitlines()
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        s = "\n".join(lines).strip()
    start = s.find("{")
    end = s.rfind("}")
    if start != -1 and end != -1 and end > start:
        s = s[start : end + 1]
    obj = json.loads(s)
    if not isinstance(obj, dict):
        raise ValueError("Model response is not a JSON object")
    return obj


def call_openai_compatible(
    *,
    api_base: str,
    api_key: str,
    model: str,
    system_prompt: str,
    user_payload: str,
    timeout: int = 120,
) -> str:
    url = api_base.rstrip("/") + "/chat/completions"
    body = {
        "model": model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_payload},
        ],
    }
    headers = {"Content-Type": "application/json", "User-Agent": "mc-modpack-l10n-toolkit/1.0"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"]


def call_gemini_api(
    *,
    api_key: str,
    model: str,
    system_prompt: str,
    user_payload: str,
    timeout: int = 120,
) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    body = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_payload}]}],
        "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["candidates"][0]["content"]["parts"][0]["text"]


def translate_dict_in_batches(
    en_dict: dict[str, str],
    *,
    provider: str = "openai",
    api_base: str = "https://api.openai.com/v1",
    api_key: str = "",
    model: str = "gpt-4o-mini",
    glossary: Glossary | None = None,
    batch_size: int = 60,
    checkpoint_path: str | None = None,
    context_hint: str = "Minecraft 模组语言文件",
    is_patchouli: bool = False,
) -> dict[str, Any]:
    """Translate a flat {key: en_str} dict with glossary matching, checkpointing, and placeholder verification."""
    translated: dict[str, str] = {}
    if checkpoint_path and os.path.isfile(checkpoint_path):
        try:
            loaded = json.load(open(checkpoint_path, encoding="utf-8"))
            if isinstance(loaded, dict):
                translated.update({k: v for k, v in loaded.items() if isinstance(v, str) and v.strip()})
        except Exception:
            pass

    pending_keys = [k for k in sorted(en_dict.keys()) if k not in translated and isinstance(en_dict[k], str) and en_dict[k].strip()]
    failed_keys: list[str] = []

    for i in range(0, len(pending_keys), batch_size):
        chunk_keys = pending_keys[i : i + batch_size]
        chunk = {k: en_dict[k] for k in chunk_keys}
        g_block = glossary.format_prompt_block(list(chunk.values())) if glossary else ""
        sys_prompt = build_system_prompt(g_block, context_hint=context_hint)
        user_payload = json.dumps(chunk, ensure_ascii=False, indent=2)

        parsed: dict[str, Any] | None = None
        for attempt in range(3):
            try:
                if provider == "gemini":
                    raw = call_gemini_api(api_key=api_key, model=model, system_prompt=sys_prompt, user_payload=user_payload)
                elif provider == "ollama":
                    raw = call_openai_compatible(
                        api_base=api_base or "http://localhost:11434/v1",
                        api_key=api_key or "ollama",
                        model=model,
                        system_prompt=sys_prompt,
                        user_payload=user_payload,
                    )
                else:
                    raw = call_openai_compatible(
                        api_base=api_base,
                        api_key=api_key,
                        model=model,
                        system_prompt=sys_prompt,
                        user_payload=user_payload,
                    )
                parsed = _extract_json_object(raw)
                break
            except (urllib.error.URLError, json.JSONDecodeError, KeyError, ValueError):
                time.sleep(2 * (attempt + 1))

        if not parsed:
            failed_keys.extend(chunk_keys)
            continue

        for k in chunk_keys:
            val = parsed.get(k)
            if isinstance(val, str) and val.strip():
                issues = validate_translation_pair(k, chunk[k], val, is_patchouli=is_patchouli)
                hard = [x for x in issues if x["severity"] == "error"]
                if not hard:
                    translated[k] = val
                else:
                    failed_keys.append(k)
            else:
                failed_keys.append(k)

        if checkpoint_path:
            os.makedirs(os.path.dirname(os.path.abspath(checkpoint_path)), exist_ok=True)
            with open(checkpoint_path, "w", encoding="utf-8") as f:
                json.dump(translated, f, ensure_ascii=False, indent=2, sort_keys=True)

    return {
        "total": len(en_dict),
        "translated": len(translated),
        "failed_count": len(failed_keys),
        "failed_keys": failed_keys,
        "result": translated,
    }
