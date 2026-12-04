"""Traditional Chinese (zh_tw / Taiwan Standard) localization converter & validator.

Performs authentic Simplified Chinese (zh_cn) -> Taiwan Traditional Chinese (zh_tw)
adaptation rather than naive char-by-char conversion:
  1. Masks all Minecraft/Java placeholders (`%s`, `%1$s`, `{...}`, `§x`, `&x`, `$(...)`, `{image:...}`).
  2. Applies official Minecraft Taiwan `zh_tw` & D&D 5E/BG3 Taiwan lexical overrides
     (e.g. 下界合金->獄髓, 末影龙->終界龍, 潜影盒->界伏盒, 生物群系->生態域, 配置->設定).
  3. Runs OpenCC `s2twp` (Taiwan Standard Traditional + idioms) when available, with a
     zero-dependency pure-Python fallback if OpenCC is not installed.
  4. Unmasks formatting tokens 100% intact and provides reverse Simplified-leak validation for `zh_tw`.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

# Tokens that MUST NEVER be altered during zh_cn -> zh_tw conversion
SHIELD_RE = re.compile(
    r"(\{(?:image:|@)[^}]*\}"
    r"|\$\([^)]*\)"
    r"|(?<!\d)%(?:\d+\$)?[-+#0,]*\d*(?:\.\d+)?[sdifoxXegGaAbhHcCn%]"
    r"|\$?\{[A-Za-z0-9_.\-:]+\}"
    r"|[&§][0-9a-fk-orx])",
    re.IGNORECASE,
)

# Strictly Simplified-only characters that should NOT remain in pure zh_tw output
STRICT_SIMP_CHARS = set(
    "体风龙剑术师灵国与无为这来时会说经过从开关点发动对将当让给应机实变战学装护阶级击伤药觉"
    "任务书页图鉴强双边里门问间闻听视试词语话请谢买卖财宝币银铁铜钢矿块树叶实种农鱼鸟兽虫"
    "闪电鸣冻烧炽云岁纪历画诗乐声响动静远长宽轻坏恶丑错胜负赢输敌师姐后于广厂厅戏拥击摄扩"
    "据损换拣择担拟拢拦携摊断昼条东极构标检权欢归残杀气决没满汉灭热灯营争尔犹独献现环产监"
    "尽盘卢众睁确离积称稳穷竞笔节范筹简签粮红约纯纳纷纸细终组结绝络统丝经综绿维纲网罗罚罢"
    "义习翻联职肃胁脉脑脚脸脱腾兴举旧万盖蓝藏号亏处虚卫补制复袭见观览觉亲计订讯记设许诉诊"
    "询该详误诸诺读变赞贝贞负贡贫货贯责贵费贺资赋质账赌赖赚赛赞赠赶赵越趋迹跃车轨军轩软较"
    "载辅辆辉辈轮转辖办辞迎返进违连递适遭遮迁选遗避还迈邮乡邻郑邓醒释针钉钓铃铭衔销锋锄锡"
    "录锦键锅锻镇镜钟铸闭闲闷闸闹阅阁阀队际陆陈险随隐隶只杂鸡难雾静顶项顺须预领头频颗题额"
    "颜愿类顾显飞饥饭饮饲饱饰饼养餐余马驯驳驻驾驶骆骇验骑骗骚驱骄惊发松斗郁鲁鲜鲤鲸鸦鸭鸿"
    "鸽鹅鹰盐麦面党齐齿龟莱圣锻铸阵营环节储样频"
)
# Keep only characters that truly differ from Big5/Traditional standard
def _is_big5(ch: str) -> bool:
    try:
        ch.encode("big5")
        return True
    except UnicodeEncodeError:
        return False


STRICT_SIMP_ONLY = {c for c in STRICT_SIMP_CHARS if not _is_big5(c)}

# Minimal zero-dependency fallback character table (used only if opencc is not installed)
_FALLBACK_S2T = str.maketrans({
    "体": "體", "风": "風", "龙": "龍", "剑": "劍", "术": "術", "师": "師", "灵": "靈", "国": "國",
    "与": "與", "无": "無", "为": "為", "这": "這", "来": "來", "时": "時", "会": "會", "说": "說",
    "经": "經", "过": "過", "从": "從", "开": "開", "关": "關", "点": "點", "发": "發", "动": "動",
    "对": "對", "将": "將", "当": "當", "让": "讓", "给": "給", "应": "應", "机": "機", "实": "實",
    "变": "變", "战": "戰", "学": "學", "装": "裝", "护": "護", "阶": "階", "级": "級", "击": "擊",
    "伤": "傷", "药": "藥", "觉": "覺", "务": "務", "书": "書", "页": "頁", "图": "圖", "鉴": "鑑",
    "强": "強", "双": "雙", "边": "邊", "里": "裡", "门": "門", "问": "問", "间": "間", "闻": "聞",
    "听": "聽", "视": "視", "试": "試", "词": "詞", "语": "語", "话": "話", "请": "請", "谢": "謝",
    "买": "買", "卖": "賣", "财": "財", "宝": "寶", "币": "幣", "银": "銀", "铁": "鐵", "铜": "銅",
    "钢": "鋼", "矿": "礦", "块": "塊", "树": "樹", "叶": "葉", "种": "種", "农": "農", "鱼": "魚",
    "鸟": "鳥", "兽": "獸", "虫": "蟲", "闪": "閃", "电": "電", "鸣": "鳴", "冻": "凍", "烧": "燒",
    "炽": "熾", "云": "雲", "岁": "歲", "纪": "紀", "历": "曆", "画": "畫", "诗": "詩", "乐": "樂",
    "声": "聲", "响": "響", "静": "靜", "远": "遠", "长": "長", "宽": "寬", "轻": "輕", "坏": "壞",
    "恶": "惡", "丑": "醜", "错": "錯", "胜": "勝", "负": "負", "赢": "贏", "输": "輸", "敌": "敵",
    "后": "後", "于": "於", "广": "廣", "厂": "廠", "厅": "廳", "戏": "戲", "拥": "擁", "摄": "攝",
    "扩": "擴", "据": "據", "损": "損", "换": "換", "择": "擇", "担": "擔", "断": "斷", "条": "條",
    "东": "東", "极": "極", "构": "構", "标": "標", "检": "檢", "权": "權", "欢": "歡", "归": "歸",
    "残": "殘", "杀": "殺", "气": "氣", "决": "決", "没": "沒", "满": "滿", "汉": "漢", "灭": "滅",
    "热": "熱", "灯": "燈", "营": "營", "争": "爭", "独": "獨", "献": "獻", "现": "現", "环": "環",
    "产": "產", "监": "監", "尽": "盡", "盘": "盤", "众": "眾", "确": "確", "离": "離", "积": "積",
    "称": "稱", "稳": "穩", "穷": "窮", "竞": "競", "笔": "筆", "节": "節", "范": "範", "简": "簡",
    "签": "簽", "粮": "糧", "红": "紅", "约": "約", "纯": "純", "纳": "納", "纷": "紛", "纸": "紙",
    "细": "細", "终": "終", "组": "組", "结": "結", "绝": "絕", "络": "絡", "统": "統", "丝": "絲",
    "综": "綜", "绿": "綠", "维": "維", "纲": "網", "网": "網", "罗": "羅", "罚": "罰", "罢": "罷",
    "义": "義", "习": "習", "联": "聯", "职": "職", "脉": "脈", "脑": "腦", "脚": "腳", "脸": "臉",
    "脱": "脫", "腾": "騰", "兴": "興", "举": "舉", "旧": "舊", "万": "萬", "盖": "蓋", "蓝": "藍",
    "藏": "藏", "号": "號", "亏": "虧", "处": "處", "虚": "虛", "卫": "衛", "补": "補", "制": "製",
    "复": "複", "袭": "襲", "见": "見", "观": "觀", "览": "覽", "亲": "親", "计": "計", "订": "訂",
    "讯": "訊", "记": "記", "设": "設", "许": "許", "诉": "訴", "诊": "診", "询": "詢", "该": "該",
    "详": "詳", "误": "誤", "诸": "諸", "诺": "諾", "读": "讀", "赞": "讚", "贝": "貝", "贞": "貞",
    "贡": "貢", "贫": "貧", "货": "貨", "贯": "貫", "责": "責", "贵": "貴", "费": "費", "贺": "賀",
    "资": "資", "赋": "賦", "质": "質", "账": "賬", "赌": "賭", "赖": "賴", "赚": "賺", "赛": "賽",
    "赠": "贈", "赶": "趕", "趋": "趨", "迹": "跡", "跃": "躍", "车": "車", "轨": "軌", "军": "軍",
    "软": "軟", "较": "較", "载": "載", "辅": "輔", "辆": "輛", "辉": "輝", "辈": "輩", "轮": "輪",
    "转": "轉", "办": "辦", "辞": "辭", "迎": "迎", "返": "返", "进": "進", "违": "違", "连": "連",
    "递": "遞", "适": "適", "遭": "遭", "遮": "遮", "迁": "遷", "选": "選", "遗": "遺", "避": "避",
    "还": "還", "迈": "邁", "邮": "郵", "乡": "鄉", "邻": "鄰", "醒": "醒", "释": "釋", "针": "針",
    "钉": "釘", "钓": "釣", "铃": "鈴", "铭": "銘", "衔": "銜", "销": "銷", "锋": "鋒", "锄": "鋤",
    "锡": "錫", "录": "錄", "锦": "錦", "键": "鍵", "锅": "鍋", "锻": "鍛", "镇": "鎮", "镜": "鏡",
    "钟": "鐘", "铸": "鑄", "闭": "閉", "闲": "閒", "闷": "悶", "闸": "閘", "闹": "鬧", "阅": "閱",
    "阁": "閣", "队": "隊", "际": "際", "陆": "陸", "陈": "陳", "险": "險", "随": "隨", "隐": "隱",
    "隶": "隸", "只": "隻", "杂": "雜", "鸡": "雞", "难": "難", "雾": "霧", "顶": "頂", "项": "項",
    "顺": "順", "须": "須", "预": "預", "领": "領", "头": "頭", "频": "頻", "颗": "顆", "题": "題",
    "额": "額", "颜": "顏", "愿": "願", "类": "類", "顾": "顧", "显": "顯", "飞": "飛", "饥": "飢",
    "饭": "飯", "饮": "飲", "饲": "飼", "饱": "飽", "饰": "飾", "饼": "餅", "养": "養", "餐": "餐",
    "余": "餘", "马": "馬", "驯": "馴", "驾": "駕", "驶": "駛", "骇": "駭", "验": "驗", "骑": "騎",
    "驱": "驅", "惊": "驚", "发": "發", "松": "鬆", "斗": "鬥", "郁": "鬱", "鲜": "鮮", "鲤": "鯉",
    "鲸": "鯨", "鸦": "鴉", "鸭": "鴨", "鸿": "鴻", "鸽": "鴿", "鹅": "鵝", "鹰": "鷹", "盐": "鹽",
    "麦": "麥", "面": "麵", "党": "黨", "齐": "齊", "齿": "齒", "龟": "龜", "莱": "萊", "圣": "聖",
    "阵": "陣", "储": "儲", "样": "樣", "备": "備",
})


def has_simplified_chinese(text: str) -> bool:
    """Detect unmistakable Simplified-only characters remaining in a zh_tw string."""
    return any(c in STRICT_SIMP_ONLY for c in text)


class TaiwanTraditionalConverter:
    """High-precision zh_cn -> zh_tw (Taiwan Official Minecraft + OpenCC s2twp) converter."""

    def __init__(self, overrides_path: str | None = None):
        self.pre_phrases: list[tuple[str, str]] = []
        self.post_phrases: list[tuple[str, str]] = []
        self._cc = None
        self.engine_name = "fallback_table"

        try:
            import opencc  # type: ignore
            self._cc = opencc.OpenCC("s2twp")
            self.engine_name = "opencc_s2twp"
        except Exception:
            self._cc = None

        if overrides_path and os.path.isfile(overrides_path):
            self.load_overrides(overrides_path)

    def load_overrides(self, path: str) -> None:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        pre = data.get("pre_s2twp_phrases", {})
        post = data.get("post_s2twp_phrases", {})
        # Longest phrases first so "下界合金锭" matches before "下界合金" before "下界"!
        self.pre_phrases = sorted(pre.items(), key=lambda x: -len(x[0]))
        self.post_phrases = sorted(post.items(), key=lambda x: -len(x[0]))

    def convert(self, text: str) -> str:
        """Convert Simplified Chinese text to authentic Taiwan Traditional Chinese (zh_tw), shielding all MC format codes."""
        if not isinstance(text, str) or not text:
            return text

        # 1. Shield formatting codes, placeholders, Patchouli tags, image tags
        tokens: list[str] = []

        def _mask(m: re.Match[str]) -> str:
            idx = len(tokens)
            tokens.append(m.group(0))
            return f"\uE000{idx}\uE001"

        masked = SHIELD_RE.sub(_mask, text)

        # 2. Pre-s2twp official Taiwan Minecraft & D&D lexical overrides (shielding replaced phrases so s2twp doesn't mangle them)
        phrase_tokens: list[str] = []
        for src_p, dst_p in self.pre_phrases:
            if src_p in masked:
                pidx = len(phrase_tokens)
                phrase_tokens.append(dst_p)
                masked = masked.replace(src_p, f"\uE002{pidx}\uE003")

        # 3. Run OpenCC s2twp (or fallback char map)
        if self._cc is not None:
            converted = self._cc.convert(masked)
        else:
            converted = masked.translate(_FALLBACK_S2T)

        # 4. Restore pre-override Taiwan MC phrases
        for pidx, dst_p in enumerate(phrase_tokens):
            converted = converted.replace(f"\uE002{pidx}\uE003", dst_p)

        # 5. Post-cleanup phrases
        for src_p, dst_p in self.post_phrases:
            if src_p in converted:
                converted = converted.replace(src_p, dst_p)

        # 6. Restore all shielded MC format tokens 100% verbatim
        for idx, tok in enumerate(tokens):
            converted = converted.replace(f"\uE000{idx}\uE001", tok)

        return converted

    def convert_dict(self, mapping: dict[str, str]) -> dict[str, str]:
        return {k: self.convert(v) if isinstance(v, str) else v for k, v in mapping.items()}

    def convert_json_bytes(self, raw: bytes) -> bytes:
        """Convert a Patchouli/book JSON file's string values to zh_tw while keeping all keys & IDs untouched."""
        try:
            obj = json.loads(raw.decode("utf-8-sig", errors="replace"))
        except Exception:
            return raw

        TEXT_KEYS = {"name", "title", "subtitle", "text", "landing_text", "header", "description", "link_text"}

        def _walk(node: Any) -> Any:
            if isinstance(node, dict):
                out = {}
                for k, v in node.items():
                    if k in TEXT_KEYS and isinstance(v, str) and not re.match(r"^[a-z0-9_.-]+:[a-z0-9_./-]+$", v.strip()):
                        out[k] = self.convert(v)
                    else:
                        out[k] = _walk(v)
                return out
            if isinstance(node, list):
                return [_walk(x) for x in node]
            return node

        return json.dumps(_walk(obj), ensure_ascii=False, indent=2).encode("utf-8")
