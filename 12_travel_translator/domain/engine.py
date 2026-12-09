# -*- coding: utf-8 -*-
"""domain/engine.py —— 多语言实时旅游翻译官：短语/词典机器翻译 + 语言识别 + 注意力对齐。

本项目的 AI 定位（对应《人工智能导论》课程要求）：
1. 规则 + 统计混合的机器翻译：先做短语级最长匹配（短语表就是“翻译记忆库”），
   再做词典级贪心最长匹配，最后用模板规则调整语序与标点；
2. 语言识别：按字符脚本（汉字 / 假名 / 谚文 / 拉丁）投票，再用词典覆盖率加权，softmax 输出概率；
3. 分词：把句子切成保留顺序的“表面 token”，供对齐可视化与词典匹配使用；
4. 注意力对齐：用“词典锚点 + 位置核 + 字符相似度”构造打分，再经 softmax 得到源→目标 token 的
   注意力权重矩阵（缩放点积注意力的思想，特征由人工设计，因此完全可解释）。

设计原则：
- 离线：120 条旅游短语 + 词典都内置，运行期不调用任何翻译 API；
- 可解释：每条翻译都返回方法（phrase / dictionary / identity）、置信度、命中的短语 id；
- 双语字段成对输出（*_en / *_zh），前端按语言选择展示。
"""

# 标准库：正则（分词与脚本识别）、数学（softmax 与位置核）
import math  # exp / sqrt
import re  # 正则切分
from datetime import datetime  # 历史时间戳

# Flask：蓝图与请求
from flask import Blueprint, request, jsonify, current_app  # 路由对象

# 蓝图：create_app 会挂到 /api 前缀，真实路径为 /api/engine/...
bp = Blueprint("travel_translator_engine", __name__)

# 支持的语言（顺序即界面顺序）：键用于接口，code 用于语音合成。
LANGUAGES = [
    {"id": "zh", "en": "Chinese", "zh": "中文", "native": "中文", "speech": "zh-CN", "script": "han"},
    {"id": "en", "en": "English", "zh": "英语", "native": "English", "speech": "en-US", "script": "latin"},
    {"id": "ja", "en": "Japanese", "zh": "日语", "native": "日本語", "speech": "ja-JP", "script": "kana"},
    {"id": "ko", "en": "Korean", "zh": "韩语", "native": "한국어", "speech": "ko-KR", "script": "hangul"},
]
LANG_IDS = [l["id"] for l in LANGUAGES]  # 语言 id 列表
LANG_LABEL = {l["id"]: l for l in LANGUAGES}  # id -> 语言元信息

# 短语分类：点餐 / 问路 / 购物 / 酒店 / 紧急。
CATEGORIES = [
    {"id": "dining", "en": "Dining", "zh": "点餐", "icon": "🍜"},
    {"id": "directions", "en": "Directions", "zh": "问路", "icon": "🧭"},
    {"id": "shopping", "en": "Shopping", "zh": "购物", "icon": "🛍"},
    {"id": "hotel", "en": "Hotel", "zh": "酒店", "icon": "🛏"},
    {"id": "emergency", "en": "Emergency", "zh": "紧急", "icon": "🚑"},
]
CATEGORY_INDEX = {c["id"]: c for c in CATEGORIES}  # 分类索引

# ---------------------------------------------------------------------------
# 一、120 条旅行场景短语（5 类 × 24 条，四语对照）
# ---------------------------------------------------------------------------
# 每条格式：(id, 分类, 中文, 英文, 日文, 韩文)
PHRASE_ROWS = [
    # ---------------- 点餐 dining ----------------
    ("d01", "dining", "请给我看一下菜单。", "May I see the menu, please?", "メニューを見せてください。", "메뉴를 보여 주세요."),
    ("d02", "dining", "有英文菜单吗？", "Do you have an English menu?", "英語のメニューはありますか。", "영어 메뉴가 있나요?"),
    ("d03", "dining", "我要这个。", "I would like this one.", "これをください。", "이걸로 주세요."),
    ("d04", "dining", "请给我两杯水。", "Two glasses of water, please.", "水を二つください。", "물 두 잔 주세요."),
    ("d05", "dining", "这道菜辣吗？", "Is this dish spicy?", "この料理は辛いですか。", "이 요리는 매운가요?"),
    ("d06", "dining", "请不要放香菜。", "No cilantro, please.", "パクチーを入れないでください。", "고수를 빼 주세요."),
    ("d07", "dining", "我对花生过敏。", "I am allergic to peanuts.", "ピーナッツアレルギーがあります。",
     "저는 땅콩 알레르기가 있어요."),
    ("d08", "dining", "有什么推荐的菜？", "What do you recommend?", "おすすめは何ですか。", "추천 메뉴가 뭐예요?"),
    ("d09", "dining", "请再来一碗米饭。", "Another bowl of rice, please.", "ご飯をもう一杯ください。", "밥 한 공기 더 주세요."),
    ("d10", "dining", "这个太咸了。", "This is too salty.", "これは塩辛すぎます。", "이건 너무 짜요."),
    ("d11", "dining", "买单，谢谢。", "The bill, please.", "お会計をお願いします。", "계산서 주세요."),
    ("d12", "dining", "可以刷卡吗？", "Can I pay by card?", "カードは使えますか。", "카드로 계산할 수 있나요?"),
    ("d13", "dining", "有素食吗？", "Do you have vegetarian options?", "ベジタリアン料理はありますか。", "채식 메뉴가 있나요?"),
    ("d14", "dining", "请少放辣。", "Less spicy, please.", "辛さを控えめにしてください。", "덜 맵게 해 주세요."),
    ("d15", "dining", "附近有好吃的面馆吗？", "Is there a good noodle shop nearby?", "近くにおいしい麺屋はありますか。",
     "근처에 맛있는 국수집이 있나요?"),
    ("d16", "dining", "我要一杯热茶。", "A cup of hot tea, please.", "温かいお茶を一杯ください。", "따뜻한 차 한 잔 주세요."),
    ("d17", "dining", "这道菜要等多久？", "How long does this dish take?", "この料理はどのくらいかかりますか。",
     "이 요리는 얼마나 걸리나요?"),
    ("d18", "dining", "可以打包吗？", "Could I have this to go?", "持ち帰りできますか。", "포장해 주실 수 있나요?"),
    ("d19", "dining", "请给我一双筷子。", "Please give me a pair of chopsticks.", "お箸をください。", "젓가락 주세요."),
    (
        "d20", "dining", "有儿童餐具吗？", "Do you have children's cutlery?", "子ども用の食器はありますか。",
        "어린이 식기가 있나요?"),
    (
        "d21", "dining", "今天的特色菜是什么？", "What is today's special?", "今日の日替わりは何ですか。",
        "오늘의 특선 메뉴는 뭐예요?"),
    ("d22", "dining", "请分开结账。", "Separate bills, please.", "別々に会計してください。", "따로 계산해 주세요."),
    ("d23", "dining", "味道很好，谢谢。", "It tastes great, thank you.", "とてもおいしいです、ありがとう。",
     "정말 맛있어요, 감사합니다."),
    ("d24", "dining", "请问洗手间在哪里？", "Where is the restroom?", "お手洗いはどこですか。", "화장실이 어디예요?"),
    # ---------------- 问路 directions ----------------
    ("r01", "directions", "请问地铁站怎么走？", "How do I get to the metro station?", "地下鉄の駅へはどう行きますか。",
     "지하철역에 어떻게 가나요?"),
    ("r02", "directions", "去西湖怎么走？", "How do I get to West Lake?", "西湖へはどう行きますか。", "서호에 어떻게 가나요?"),
    ("r03", "directions", "打车到机场要多久？", "How long is the taxi ride to the airport?",
     "空港までタクシーでどのくらいですか。", "공항까지 택시로 얼마나 걸리나요?"),
    ("r04", "directions", "这趟车到火车站吗？", "Does this bus go to the railway station?", "このバスは駅に行きますか。",
     "이 버스는 기차역에 가나요?"),
    ("r05", "directions", "请在地图上指给我看。", "Please show me on the map.", "地図で示してください。", "지도에서 보여 주세요."),
    ("r06", "directions", "我迷路了。", "I am lost.", "道に迷いました。", "길을 잃었어요."),
    ("r07", "directions", "这里离市中心远吗？", "Is it far from the city centre?", "ここは中心街から遠いですか。",
     "여기서 시내까지 먼가요?"),
    ("r08", "directions", "步行要多久？", "How long does it take on foot?", "歩いてどのくらいですか。", "걸어서 얼마나 걸리나요?"),
    ("r09", "directions", "下一班车几点？", "When is the next bus?", "次のバスは何時ですか。", "다음 버스는 몇 시예요?"),
    ("r10", "directions", "我应该在哪个站下车？", "Which stop should I get off at?", "どの駅で降りればいいですか。",
     "어느 역에서 내려야 하나요?"),
    ("r11", "directions", "请把我送到这个地址。", "Please take me to this address.", "この住所までお願いします。",
     "이 주소로 가 주세요."),
    ("r12", "directions", "一直走，然后左转。", "Go straight and turn left.", "まっすぐ行って左に曲がってください。",
     "쭉 가서 왼쪽으로 도세요."),
    ("r13", "directions", "右转就到了。", "Turn right and you are there.", "右に曲がれば着きます。", "오른쪽으로 도시면 도착이에요."),
    ("r14", "directions", "有直达的车吗？", "Is there a direct connection?", "直通の便はありますか。", "직행편이 있나요?"),
    ("r15", "directions", "这附近有公交车站吗？", "Is there a bus stop nearby?", "近くにバス停はありますか。",
     "근처에 버스 정류장이 있나요?"),
    ("r16", "directions", "我要买一张地铁票。", "I would like a metro ticket.", "地下鉄の切符を一枚ください。",
     "지하철 표 한 장 주세요."),
    ("r17", "directions", "请问出口在哪边？", "Which way is the exit?", "出口はどちらですか。", "출구가 어느 쪽이에요?"),
    ("r18", "directions", "可以帮我叫一辆出租车吗？", "Could you call a taxi for me?", "タクシーを呼んでいただけますか。",
     "택시를 불러 주시겠어요?"),
    ("r19", "directions", "这条路堵车吗？", "Is this road congested?", "この道は渋滞していますか。", "이 길은 막히나요?"),
    ("r20", "directions", "到大运河要坐几站？", "How many stops to the Grand Canal?", "大運河まで何駅ですか。",
     "대운하까지 몇 정거장이에요?"),
    ("r21", "directions", "我坐错车了。", "I took the wrong train.", "電車を間違えました。", "차를 잘못 탔어요."),
    ("r22", "directions", "请开慢一点。", "Please drive slowly.", "もう少しゆっくり走ってください。", "조금 천천히 가 주세요."),
    ("r23", "directions", "到了请告诉我。", "Please tell me when we arrive.", "着いたら教えてください。", "도착하면 알려 주세요."),
    ("r24", "directions", "去灵隐寺坐什么车？", "Which bus goes to Lingyin Temple?", "霊隠寺へは何で行きますか。",
     "영은사에는 무슨 차로 가나요?"),
    # ---------------- 购物 shopping ----------------
    ("s01", "shopping", "这个多少钱？", "How much is this?", "これはいくらですか。", "이거 얼마예요?"),
    (
        "s02", "shopping", "太贵了，能便宜点吗？", "Too expensive - can you make it cheaper?",
        "高すぎます、安くなりませんか。",
        "너무 비싸요, 좀 깎아 주세요."),
    ("s03", "shopping", "我可以试穿吗？", "May I try it on?", "試着してもいいですか。", "입어 봐도 되나요?"),
    ("s04", "shopping", "有大一号的吗？", "Do you have a larger size?", "もう一つ大きいサイズはありますか。",
     "한 사이즈 큰 거 있나요?"),
    ("s05", "shopping", "有别的颜色吗？", "Do you have another colour?", "他の色はありますか。", "다른 색상 있나요?"),
    ("s06", "shopping", "我想买这个。", "I will take this one.", "これを買います。", "이걸 살게요."),
    ("s07", "shopping", "可以退税吗？", "Can I get a tax refund?", "免税できますか。", "택스 리펀드 되나요?"),
    ("s08", "shopping", "请给我一张收据。", "A receipt, please.", "レシートをください。", "영수증 주세요."),
    ("s09", "shopping", "这个是真丝的吗？", "Is this real silk?", "これは本物のシルクですか。", "이거 진짜 실크인가요?"),
    ("s10", "shopping", "有龙井茶吗？", "Do you sell Longjing tea?", "龍井茶はありますか。", "용정차 있나요?"),
    ("s11", "shopping", "可以寄到国外吗？", "Can you ship it abroad?", "海外へ発送できますか。", "해외로 보낼 수 있나요?"),
    ("s12", "shopping", "我只看一看。", "I am just looking.", "見ているだけです。", "그냥 구경하는 거예요."),
    ("s13", "shopping", "这个能打折吗？", "Is there a discount on this?", "割引はありますか。", "할인되나요?"),
    ("s14", "shopping", "请再给我一个袋子。", "Another bag, please.", "袋をもう一枚ください。", "봉투 하나 더 주세요."),
    ("s15", "shopping", "营业到几点？", "Until what time are you open?", "何時まで営業していますか。", "몇 시까지 영업하나요?"),
    ("s16", "shopping", "附近有药店吗？", "Is there a pharmacy nearby?", "近くに薬局はありますか。", "근처에 약국이 있나요?"),
    ("s17", "shopping", "这条围巾是什么材质的？", "What material is this scarf?", "このスカーフは何の素材ですか。",
     "이 목도리는 무슨 재질이에요?"),
    ("s18", "shopping", "我要两件。", "I will take two.", "二つください。", "두 개 주세요."),
    ("s19", "shopping", "可以手机支付吗？", "Can I pay by mobile?", "スマホ決済はできますか。", "모바일 결제 되나요?"),
    ("s20", "shopping", "有中文说明书吗？", "Is there a Chinese manual?", "中国語の説明書はありますか。", "중국어 설명서 있나요?"),
    ("s21", "shopping", "这个容易坏吗？", "Is this fragile?", "これは壊れやすいですか。", "이거 쉽게 깨지나요?"),
    ("s22", "shopping", "请帮我包成礼物。", "Please gift wrap it.", "プレゼント用に包んでください。", "선물 포장해 주세요."),
    ("s23", "shopping", "我明天再来看看。", "I will come back tomorrow.", "明日また来ます。", "내일 다시 올게요."),
    ("s24", "shopping", "请问市场在哪里？", "Where is the market?", "市場はどこですか。", "시장이 어디예요?"),
    # ---------------- 酒店 hotel ----------------
    ("h01", "hotel", "我预订了一个房间。", "I have a reservation.", "部屋を予約しています。", "방을 예약했어요."),
    ("h02", "hotel", "还有空房吗？", "Do you have any rooms available?", "空いている部屋はありますか。", "빈 방 있나요?"),
    ("h03", "hotel", "我想住两晚。", "I would like to stay two nights.", "二泊したいです。", "이틀 묵고 싶어요."),
    ("h04", "hotel", "含早餐吗？", "Is breakfast included?", "朝食は付いていますか。", "조식 포함인가요?"),
    ("h05", "hotel", "几点可以入住？", "What time is check-in?", "チェックインは何時ですか。", "체크인은 몇 시예요?"),
    ("h06", "hotel", "可以寄存行李吗？", "Can I leave my luggage here?", "荷物を預かってもらえますか。", "짐을 맡길 수 있나요?"),
    ("h07", "hotel", "房间的无线网络密码是多少？", "What is the Wi-Fi password?", "Wi-Fiのパスワードは何ですか。",
     "와이파이 비밀번호가 뭐예요?"),
    ("h08", "hotel", "空调坏了。", "The air conditioner is not working.", "エアコンが壊れています。", "에어컨이 고장 났어요."),
    ("h09", "hotel", "请再给我一条毛巾。", "Another towel, please.", "タオルをもう一枚ください。", "수건 하나 더 주세요."),
    ("h10", "hotel", "可以延迟退房吗？", "Could I have a late check-out?", "レイトチェックアウトはできますか。",
     "늦게 체크아웃할 수 있나요?"),
    ("h11", "hotel", "我要退房。", "I would like to check out.", "チェックアウトをお願いします。", "체크아웃할게요."),
    ("h12", "hotel", "请帮我叫醒服务。", "A wake-up call, please.", "モーニングコールをお願いします。", "모닝콜 부탁드려요."),
    ("h13", "hotel", "房间太吵了。", "The room is too noisy.", "部屋がうるさいです。", "방이 너무 시끄러워요."),
    ("h14", "hotel", "可以换一个房间吗？", "Could I change rooms?", "部屋を変えてもらえますか。", "방을 바꿀 수 있나요?"),
    ("h15", "hotel", "热水没有出来。", "There is no hot water.", "お湯が出ません。", "온수가 안 나와요."),
    ("h16", "hotel", "请问电梯在哪里？", "Where is the lift?", "エレベーターはどこですか。", "엘리베이터가 어디예요?"),
    ("h17", "hotel", "可以帮我叫一辆车吗？", "Could you call a car for me?", "車を呼んでもらえますか。", "차를 불러 주시겠어요?"),
    ("h18", "hotel", "早餐几点开始？", "What time does breakfast start?", "朝食は何時からですか。", "조식은 몇 시부터예요?"),
    ("h19", "hotel", "我要一间大床房。", "I would like a double room.", "ダブルルームをお願いします。", "더블룸으로 주세요."),
    ("h20", "hotel", "有江景房吗？", "Do you have a river-view room?", "川が見える部屋はありますか。", "강이 보이는 방 있나요?"),
    ("h21", "hotel", "请帮我保管这个箱子。", "Please keep this case for me.", "この荷物を預かってください。",
     "이 가방을 맡아 주세요."),
    ("h22", "hotel", "我的房卡不能用了。", "My key card does not work.", "カードキーが使えません。", "카드키가 안 돼요."),
    ("h23", "hotel", "可以开发票吗？", "Could I have an invoice?", "領収書をいただけますか。", "영수증 발급해 주시겠어요?"),
    ("h24", "hotel", "谢谢你，住得很舒服。", "Thank you, the stay was pleasant.", "ありがとうございました、快適でした。",
     "감사합니다, 편안히 지냈어요."),
    # ---------------- 紧急 emergency ----------------
    ("e01", "emergency", "请帮帮我。", "Please help me.", "助けてください。", "도와주세요."),
    ("e02", "emergency", "我需要看医生。", "I need to see a doctor.", "医者に診てもらいたいです。", "의사를 만나야 해요."),
    ("e03", "emergency", "请叫救护车。", "Please call an ambulance.", "救急車を呼んでください。", "구급차를 불러 주세요."),
    ("e04", "emergency", "我的护照丢了。", "I lost my passport.", "パスポートをなくしました。", "여권을 잃어버렸어요."),
    ("e05", "emergency", "我的钱包被偷了。", "My wallet was stolen.", "財布を盗まれました。", "지갑을 도난당했어요."),
    ("e06", "emergency", "最近的医院在哪里？", "Where is the nearest hospital?", "一番近い病院はどこですか。",
     "가장 가까운 병원이 어디예요?"),
    ("e07", "emergency", "我头很痛。", "I have a bad headache.", "頭がとても痛いです。", "머리가 심하게 아파요."),
    ("e08", "emergency", "我肚子疼。", "I have a stomach ache.", "お腹が痛いです。", "배가 아파요."),
    ("e09", "emergency", "我发烧了。", "I have a fever.", "熱があります。", "열이 나요."),
    ("e10", "emergency", "我对青霉素过敏。", "I am allergic to penicillin.", "ペニシリンアレルギーがあります。",
     "페니실린 알레르기가 있어요."),
    ("e11", "emergency", "请报警。", "Please call the police.", "警察を呼んでください。", "경찰을 불러 주세요."),
    ("e12", "emergency", "我找不到我的同伴。", "I cannot find my companion.", "連れが見つかりません。", "일행을 찾을 수 없어요."),
    ("e13", "emergency", "这里有会说中文的人吗？", "Is there anyone who speaks Chinese?", "中国語を話せる人はいますか。",
     "중국어 하시는 분 계세요?"),
    ("e14", "emergency", "请帮我联系领事馆。", "Please contact my consulate.", "領事館に連絡してください。",
     "영사관에 연락해 주세요."),
    ("e15", "emergency", "我的手机没电了。", "My phone battery is dead.", "携帯の電池が切れました。", "휴대폰 배터리가 없어요."),
    (
        "e16", "emergency", "我把钥匙锁在房间里了。", "I locked the key inside the room.",
        "鍵を部屋に置いたままにしました。",
        "열쇠를 방에 두고 나왔어요."),
    ("e17", "emergency", "这里是危险的吗？", "Is it dangerous here?", "ここは危険ですか。", "여기는 위험한가요?"),
    ("e18", "emergency", "我摔倒了。", "I fell down.", "転びました。", "넘어졌어요."),
    ("e19", "emergency", "请慢一点说。", "Please speak more slowly.", "ゆっくり話してください。", "천천히 말해 주세요."),
    ("e20", "emergency", "我听不懂。", "I do not understand.", "わかりません。", "이해하지 못했어요."),
    ("e21", "emergency", "可以帮我翻译吗？", "Could you translate for me?", "通訳してもらえますか。", "통역해 주시겠어요?"),
    ("e22", "emergency", "丢失物品招领处在哪里？", "Where is lost and found?", "忘れ物センターはどこですか。",
     "분실물 센터가 어디예요?"),
    ("e23", "emergency", "我有保险。", "I have insurance.", "保険に入っています.", "보험이 있어요."),
    ("e24", "emergency", "谢谢你的帮助。", "Thank you for your help.", "助けてくれてありがとう。", "도와주셔서 감사합니다."),
]

# 组装成字典列表，便于接口直接返回。
PHRASES = []  # 短语列表
for _row in PHRASE_ROWS:  # 逐行转换
    PHRASES.append({
        "id": _row[0],  # 短语 id
        "cat": _row[1],  # 分类
        "zh": _row[2],  # 中文
        "en": _row[3],  # 英文
        "ja": _row[4],  # 日文
        "ko": _row[5],  # 韩文
    })
PHRASE_INDEX = {p["id"]: p for p in PHRASES}  # id 索引

# ---------------------------------------------------------------------------
# 二、旅行词典（词级兜底翻译；四语对照）
# ---------------------------------------------------------------------------
# 结构：{中文, 英文, 日文, 韩文}；词级匹配时按长度从长到短尝试，保证“最长匹配”。
DICT_ROWS = [
    {"zh": "你好", "en": "hello", "ja": "こんにちは", "ko": "안녕하세요"},
    {"zh": "谢谢", "en": "thank you", "ja": "ありがとう", "ko": "감사합니다"},
    {"zh": "对不起", "en": "sorry", "ja": "すみません", "ko": "죄송합니다"},
    {"zh": "请", "en": "please", "ja": "どうぞ", "ko": "부탁합니다"},
    {"zh": "是", "en": "yes", "ja": "はい", "ko": "네"},
    {"zh": "不", "en": "no", "ja": "いいえ", "ko": "아니요"},
    {"zh": "我", "en": "I", "ja": "私", "ko": "저"},
    {"zh": "你", "en": "you", "ja": "あなた", "ko": "당신"},
    {"zh": "水", "en": "water", "ja": "水", "ko": "물"},
    {"zh": "茶", "en": "tea", "ja": "お茶", "ko": "차"},
    {"zh": "咖啡", "en": "coffee", "ja": "コーヒー", "ko": "커피"},
    {"zh": "啤酒", "en": "beer", "ja": "ビール", "ko": "맥주"},
    {"zh": "米饭", "en": "rice", "ja": "ご飯", "ko": "밥"},
    {"zh": "面条", "en": "noodles", "ja": "麺", "ko": "국수"},
    {"zh": "早餐", "en": "breakfast", "ja": "朝食", "ko": "조식"},
    {"zh": "菜单", "en": "menu", "ja": "メニュー", "ko": "메뉴"},
    {"zh": "钱", "en": "money", "ja": "お金", "ko": "돈"},
    {"zh": "多少", "en": "how much", "ja": "いくら", "ko": "얼마"},
    {"zh": "便宜", "en": "cheap", "ja": "安い", "ko": "싸다"},
    {"zh": "贵", "en": "expensive", "ja": "高い", "ko": "비싸다"},
    {"zh": "好吃", "en": "delicious", "ja": "おいしい", "ko": "맛있다"},
    {"zh": "车站", "en": "station", "ja": "駅", "ko": "역"},
    {"zh": "地铁", "en": "metro", "ja": "地下鉄", "ko": "지하철"},
    {"zh": "公交", "en": "bus", "ja": "バス", "ko": "버스"},
    {"zh": "出租车", "en": "taxi", "ja": "タクシー", "ko": "택시"},
    {"zh": "火车", "en": "train", "ja": "電車", "ko": "기차"},
    {"zh": "机场", "en": "airport", "ja": "空港", "ko": "공항"},
    {"zh": "酒店", "en": "hotel", "ja": "ホテル", "ko": "호텔"},
    {"zh": "房间", "en": "room", "ja": "部屋", "ko": "방"},
    {"zh": "行李", "en": "luggage", "ja": "荷物", "ko": "짐"},
    {"zh": "医院", "en": "hospital", "ja": "病院", "ko": "병원"},
    {"zh": "药店", "en": "pharmacy", "ja": "薬局", "ko": "약국"},
    {"zh": "警察", "en": "police", "ja": "警察", "ko": "경찰"},
    {"zh": "厕所", "en": "toilet", "ja": "トイレ", "ko": "화장실"},
    {"zh": "地图", "en": "map", "ja": "地図", "ko": "지도"},
    {"zh": "票", "en": "ticket", "ja": "切符", "ko": "표"},
    {"zh": "左", "en": "left", "ja": "左", "ko": "왼쪽"},
    {"zh": "右", "en": "right", "ja": "右", "ko": "오른쪽"},
    {"zh": "直走", "en": "straight", "ja": "まっすぐ", "ko": "직진"},
    {"zh": "现在", "en": "now", "ja": "今", "ko": "지금"},
    {"zh": "今天", "en": "today", "ja": "今日", "ko": "오늘"},
    {"zh": "明天", "en": "tomorrow", "ja": "明日", "ko": "내일"},
    {"zh": "西湖", "en": "West Lake", "ja": "西湖", "ko": "서호"},
    {"zh": "灵隐寺", "en": "Lingyin Temple", "ja": "霊隠寺", "ko": "영은사"},
    {"zh": "大运河", "en": "Grand Canal", "ja": "大運河", "ko": "대운하"},
    {"zh": "龙井茶", "en": "Longjing tea", "ja": "龍井茶", "ko": "용정차"},
    {"zh": "一", "en": "one", "ja": "一", "ko": "하나"},
    {"zh": "二", "en": "two", "ja": "二", "ko": "둘"},
    {"zh": "三", "en": "three", "ja": "三", "ko": "셋"},
    {"zh": "好的", "en": "okay", "ja": "わかりました", "ko": "알겠습니다"},
    {"zh": "再见", "en": "goodbye", "ja": "さようなら", "ko": "안녕히 가세요"},
    {"zh": "帮助", "en": "help", "ja": "助け", "ko": "도움"},
    {"zh": "医生", "en": "doctor", "ja": "医者", "ko": "의사"},
    {"zh": "护照", "en": "passport", "ja": "パスポート", "ko": "여권"},
    {"zh": "钱包", "en": "wallet", "ja": "財布", "ko": "지갑"},
    {"zh": "过敏", "en": "allergy", "ja": "アレルギー", "ko": "알레르기"},
    {"zh": "折扣", "en": "discount", "ja": "割引", "ko": "할인"},
    {"zh": "收据", "en": "receipt", "ja": "レシート", "ko": "영수증"},
    {"zh": "早餐券", "en": "breakfast voucher", "ja": "朝食券", "ko": "조식 쿠폰"},
    {"zh": "想", "en": "want to", "ja": "たい", "ko": "하고 싶다"},
    {"zh": "要", "en": "need", "ja": "必要", "ko": "필요"},
    {"zh": "买", "en": "buy", "ja": "買う", "ko": "사다"},
    {"zh": "去", "en": "go", "ja": "行く", "ko": "가다"},
    {"zh": "来", "en": "come", "ja": "来る", "ko": "오다"},
    {"zh": "可以", "en": "can", "ja": "できる", "ko": "가능"},
    {"zh": "有", "en": "have", "ja": "ある", "ko": "있다"},
    {"zh": "没有", "en": "do not have", "ja": "ない", "ko": "없다"},
    {"zh": "什么", "en": "what", "ja": "何", "ko": "무엇"},
    {"zh": "哪里", "en": "where", "ja": "どこ", "ko": "어디"},
    {"zh": "多久", "en": "how long", "ja": "どのくらい", "ko": "얼마나"},
    {"zh": "怎么", "en": "how", "ja": "どう", "ko": "어떻게"},
    {"zh": "这个", "en": "this", "ja": "これ", "ko": "이것"},
    {"zh": "那个", "en": "that", "ja": "それ", "ko": "저것"},
    {"zh": "附近", "en": "nearby", "ja": "近く", "ko": "근처"},
    {"zh": "这里", "en": "here", "ja": "ここ", "ko": "여기"},
    {"zh": "两", "en": "two", "ja": "二つ", "ko": "두"},
    {"zh": "杯", "en": "cups", "ja": "杯", "ko": "잔"},
    {"zh": "太", "en": "too", "ja": "とても", "ko": "너무"},
    {"zh": "很", "en": "very", "ja": "とても", "ko": "아주"},
    {"zh": "好", "en": "good", "ja": "よい", "ko": "좋다"},
    {"zh": "等", "en": "wait", "ja": "待つ", "ko": "기다리다"},
    {"zh": "走", "en": "walk", "ja": "歩く", "ko": "걷다"},
    {"zh": "看", "en": "see", "ja": "見る", "ko": "보다"},
    {"zh": "吃", "en": "eat", "ja": "食べる", "ko": "먹다"},
    {"zh": "住", "en": "stay", "ja": "泊まる", "ko": "묵다"},
    {"zh": "现在", "en": "now", "ja": "今", "ko": "지금"},
    {"zh": "需要", "en": "need", "ja": "必要", "ko": "필요"},
    {"zh": "帮助", "en": "help", "ja": "助け", "ko": "도움"},
]

# 词典索引：语言 -> {小写词: 词条}，用于快速查找。
DICT_INDEX = {}  # {lang: {term: row}}
for _lang in LANG_IDS:  # 为每种语言建索引
    DICT_INDEX[_lang] = {row[_lang].lower().strip(): row for row in DICT_ROWS}  # 小写归一

# 源语言词条按长度降序，用于贪心最长匹配。
DICT_TERMS = {lang: sorted(DICT_INDEX[lang].keys(), key=len, reverse=True) for lang in LANG_IDS}

# 英文虚词表：译成中日韩时直接省略（这些词在目标语言里没有对应形态，保留会显得很“机翻”）。
STOP_EN = {"a", "an", "the", "is", "are", "am", "was", "were", "be", "to", "of", "and", "or", "do", "does", "did",
           "much", "some", "at", "in", "on", "for", "it"}

# 短语查找索引：语言 -> {归一化文本: 短语}（normalize_text 定义在下方第三节，这里先占位）
PHRASE_LOOKUP = {lang: {} for lang in LANG_IDS}  # 初始化


# ---------------------------------------------------------------------------
# 三、文本归一化、分词、语言识别
# ---------------------------------------------------------------------------


def normalize_text(text):
    """归一化：去空白、统一标点、转小写，用于短语精确匹配。

    为什么需要：用户输入的“请给我看一下菜单”与短语库里的“请给我看一下菜单。”
    只差一个句号，归一化后才能命中，避免退化成词典逐词翻译。
    """
    text = (text or "").strip().lower()  # 去空白并小写（拉丁字母）
    text = re.sub(r"[\s]+", "", text)  # 去掉所有空白
    text = re.sub(r"[.,!?;:，。！？；：、\"'“”‘’()（）\[\]【】]", "", text)  # 去掉中英标点
    return text  # 返回归一化文本


# 短语索引：用与查询一致的归一化函数建一次键，保证查得到。
PHRASE_LOOKUP = {lang: {} for lang in LANG_IDS}  # 重新初始化
for _p in PHRASES:  # 遍历短语
    for _lang in LANG_IDS:  # 每种语言
        PHRASE_LOOKUP[_lang][normalize_text(_p[_lang])] = _p  # 归一化键


def surface_tokens(text):
    """把文本切成“保留顺序的表面 token”，供对齐与词典匹配使用。

    切分规则（正则字符类）：
      - 连续拉丁字母（英文单词、Wi-Fi 这类复合词）
      - 连续数字
      - 单个汉字（中文/日文汉字的粒度）
      - 连续假名（日语平假名/片假名作为一个 token）
      - 连续谚文（韩语）
      - 其他单个符号（标点）
    """
    pattern = r"[A-Za-z]+(?:['-][A-Za-z]+)?|\d+|[\u4e00-\u9fff]|[\u3040-\u30ff]+|[\uac00-\ud7af]+|[^\sA-Za-z0-9\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]"  # 综合字符类
    return [m.group(0) for m in re.finditer(pattern, text or "")]  # 返回 token 列表


def script_counts(text):
    """统计四种文字脚本的字符数，是语言识别的第一层证据。"""
    text = text or ""  # 容错
    han = len(re.findall(r"[\u4e00-\u9fff]", text))  # 汉字
    kana = len(re.findall(r"[\u3040-\u30ff]", text))  # 假名（日语强特征）
    hangul = len(re.findall(r"[\uac00-\ud7af]", text))  # 谚文（韩语强特征）
    latin = len(re.findall(r"[A-Za-z]", text))  # 拉丁字母（英语）
    return {"han": han, "kana": kana, "hangul": hangul, "latin": latin}  # 返回计数


def detect_language(text):
    """语言识别：脚本投票 + 词典覆盖率加权 → softmax 概率。

    思路：假名/谚文是日语/韩语的“独占”特征，出现即强证据；
    纯汉字文本再比较中日韩三语词典覆盖率（日文里汉字也可能是“漢字”，因此需要词典兜底）。
    """
    counts = script_counts(text)  # 脚本统计
    raw = {"zh": 0.1, "en": 0.1, "ja": 0.1, "ko": 0.1}  # 各语言初始分（平滑项）
    raw["zh"] += counts["han"] * 1.0  # 汉字偏向中文
    raw["ja"] += counts["han"] * 0.35 + counts["kana"] * 2.4  # 假名强烈指向日语
    raw["ko"] += counts["hangul"] * 2.6  # 谚文强烈指向韩语
    raw["en"] += counts["latin"] * 0.9  # 拉丁字母指向英语
    normalized = normalize_text(text)  # 归一化
    for lang in LANG_IDS:  # 词典覆盖率加分
        terms = DICT_TERMS[lang]  # 该语言词条
        hits = 0  # 命中数
        for term in terms[:40]:  # 只用较长的词条，避免单字噪声
            if term and term in normalized:  # 子串命中
                hits += 1  # 计数
        raw[lang] += hits * 0.8  # 覆盖率加权
    total_chars = max(1, counts["han"] + counts["kana"] + counts["hangul"] + counts["latin"])  # 总字符数
    if total_chars and counts["kana"] == 0 and counts["hangul"] == 0:  # 纯汉字 / 纯拉丁
        if counts["han"] > counts["latin"]:  # 汉字更多
            raw["ja"] *= 0.55  # 压低日语（无假名时不太可能是日语）
        else:  # 拉丁更多
            raw["zh"] *= 0.4  # 压低中文
    values = [raw[l] for l in LANG_IDS]  # 取分数
    peak = max(values)  # 最大值，做数值稳定处理
    exps = [math.exp(v - peak) for v in values]  # softmax 分子
    total = sum(exps) or 1.0  # 分母
    probs = {lang: round(exps[i] / total, 4) for i, lang in enumerate(LANG_IDS)}  # 归一化概率
    best = max(probs, key=probs.get)  # 最大概率语言
    return {"lang": best, "probabilities": probs, "scripts": counts}  # 返回


# ---------------------------------------------------------------------------
# 四、翻译：短语最长匹配 → 词典贪心匹配 → 语序模板
# ---------------------------------------------------------------------------


def match_phrase(sentence, source):
    """在短语库里找最匹配的一条：先精确，再按 token 重合度做模糊匹配。"""
    key = normalize_text(sentence)  # 归一化
    if not key:  # 空句
        return None, 0.0  # 无匹配
    exact = PHRASE_LOOKUP.get(source, {}).get(key)  # 精确命中
    if exact is not None:  # 命中
        return exact, 1.0  # 置信度 1
    src_tokens = set(surface_tokens(key))  # 待匹配 token 集合
    best = None  # 最优短语
    best_score = 0.0  # 最优分数
    for phrase in PHRASES:  # 遍历短语库
        ref = set(surface_tokens(normalize_text(phrase[source])))  # 短语 token 集合
        if not ref:  # 保护
            continue  # 跳过
        inter = len(src_tokens & ref)  # 交集
        score = inter / float(len(ref))  # 召回率（短语被覆盖的比例）
        if score > best_score:  # 更优
            best_score = score  # 记录
            best = phrase  # 记录短语
    if best is not None and best_score >= 0.86:  # 足够像才算命中
        return best, round(min(0.95, 0.6 + best_score * 0.35), 3)  # 返回短语与置信度
    return None, round(best_score, 3)  # 未命中，返回相似度供解释


def dictionary_translate(sentence, source, target):
    """词典贪心最长匹配逐词翻译，返回译句、未收录词与原位对照。

    这是“基于规则/词典的机器翻译”的经典做法：
    从左到右扫描，每一步尝试最长词条匹配，命中就输出目标词，否则原样保留并记为未收录。
    """
    text = (sentence or "").strip()  # 去空白
    if source == target:  # 同语言直接返回
        return {"text": text, "unknown": [], "pairs": [], "coverage": 1.0}  # 原样
    lowered = text.lower()  # 拉丁语言小写匹配
    out = []  # 目标词序列
    unknown = []  # 未收录片段
    pairs = []  # (源词, 目标词) 对照，供对齐使用
    matched_chars = 0  # 已翻译字符数
    if source in ("en", "ko"):  # 拉丁 / 谚文有空格分词，按“词”匹配
        words = re.findall(r"[A-Za-z']+|\d+|[^\sA-Za-z'\d]", text)  # 保留词与标点
        index = 0  # 词指针
        while index < len(words):  # 逐词扫描
            matched = False  # 本位置是否命中
            for span in (3, 2, 1):  # 先试三词、再两词、最后单词
                if index + span > len(words):  # 越界
                    continue  # 跳过
                candidate = " ".join(words[index:index + span]).lower()  # 候选词组
                row = DICT_INDEX[source].get(candidate)  # 查词典（整词匹配，杜绝 where→I 这类误命中）
                if row:  # 命中
                    out.append(row[target])  # 输出目标词
                    pairs.append([candidate, row[target]])  # 记录对照
                    matched_chars += len(candidate)  # 统计覆盖
                    index += span  # 前进
                    matched = True  # 标记命中
                    break  # 跳出
            if matched:  # 已处理
                continue  # 继续下一个词
            word = words[index]  # 当前词
            if re.match(r"[A-Za-z\uac00-\ud7af0-9]", word):  # 实词
                unknown.append(word)  # 记为未收录
                if not (target in ("zh", "ja", "ko") and word.lower() in STOP_EN):  # 译成中日韩时省略英文虚词
                    out.append(word)  # 原样保留
            index += 1  # 前进一个词
    else:  # 中日文没有空格，按字符贪心最长匹配
        terms = DICT_TERMS[source]  # 词条（长的在前）
        pos = 0  # 扫描位置
        while pos < len(lowered):  # 逐个位置扫描
            hit = None  # 当前命中的词条
            for term in terms:  # 最长优先
                if term and lowered.startswith(term, pos):  # 该位置能否匹配
                    hit = term  # 记录
                    break  # 找到最长的一条即止
            if hit:  # 命中
                row = DICT_INDEX[source][hit]  # 词条
                out.append(row[target])  # 输出目标词
                pairs.append([hit, row[target]])  # 记录对照
                matched_chars += len(hit)  # 统计覆盖
                pos += len(hit)  # 前进
            else:  # 未命中
                ch = text[pos]  # 原字符
                if re.match(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af0-9A-Za-z]", ch):  # 只有实词才保留
                    unknown.append(ch)  # 记录未收录
                    out.append(ch)  # 原样保留
                pos += 1  # 前进一格（标点丢弃，由后处理补）
    joiner = " " if target in ("en", "ko") else ""  # 英文/韩文用空格连接
    translated = joiner.join([w for w in out if w])  # 拼成句子
    if target == "en" and translated:  # 英文首字母大写
        translated = translated[0].upper() + translated[1:]  # 首字母大写
    coverage = matched_chars / float(max(1, len(normalize_text(text))))  # 覆盖率
    return {"text": translated, "unknown": unknown, "pairs": pairs, "coverage": round(coverage, 3)}


def _sentence_rule(sentence, target, is_question):
    """模板规则：按目标语言补齐标点与疑问语尾（规则式机器翻译的后处理）。

    真实系统里这一步叫“形态生成 / 后处理”，我们只实现旅游场景最常见的几条规则。
    """
    text = sentence.strip()  # 去空白
    if not text:  # 空串
        return text  # 直接返回
    if target == "en":  # 英语
        return text + ("?" if is_question and not text.endswith("?") else ".")  # 补问号或句号
    if target == "zh":  # 中文
        return text + ("？" if is_question and not text.endswith("？") else "。")  # 补全角标点
    if target == "ja":  # 日语
        if is_question:  # 疑问句
            return text + ("" if text.endswith("か。") else "か。")  # 加「か。」
        return text + ("" if text.endswith("。") else "。")  # 陈述句加句号
    if target == "ko":  # 韩语
        if is_question:  # 疑问句
            return text + ("" if text.endswith("까?") else "까?")  # 加疑问语尾
        return text + ("" if text.endswith(".") else ".")  # 陈述句加句号
    return text  # 未知语言原样返回


def translate_sentence(sentence, source, target):
    """翻译单句：短语命中优先，否则退化为词典翻译，最后做标点后处理。"""
    phrase, score = match_phrase(sentence, source)  # 短语匹配
    is_question = bool(re.search(r"[?？]|吗|什么|哪|几|多少|怎么", sentence))  # 粗判疑问句
    if phrase is not None:  # 命中短语
        text = phrase[target]  # 取目标语言原文
        return {
            "text": text,  # 译文
            "method": "phrase",  # 方法标记
            "confidence": score,  # 置信度
            "phrase_id": phrase["id"],  # 命中短语 id
            "cat": phrase["cat"],  # 分类
            "unknown": [],  # 无未收录词
            "pairs": [[sentence.strip(), text]],  # 整句对照（对齐用）
        }
    result = dictionary_translate(sentence, source, target)  # 词典翻译
    text = _sentence_rule(result["text"], target, is_question)  # 后处理
    return {
        "text": text,  # 译文
        "method": "dictionary",  # 方法标记
        "confidence": round(max(0.25, min(0.75, 0.3 + result["coverage"] * 0.45)), 3),  # 按覆盖率给置信度
        "phrase_id": None,  # 没有短语
        "cat": None,  # 没有分类
        "unknown": result["unknown"][:12],  # 未收录词（截断）
        "pairs": result["pairs"],  # 词级对照
        "coverage": result["coverage"],  # 覆盖率
    }


def translate_text(text, source, target):
    """整段翻译：按句切分后逐句翻译，再合并，并给出语言识别与统计信息。"""
    text = (text or "").strip()  # 去空白
    if not text:  # 空输入
        return None  # 交给路由返回 400
    detection = detect_language(text)  # 语言识别
    if source in ("auto", "", None):  # 自动识别
        source = detection["lang"]  # 使用识别结果
    if source not in LANG_IDS:  # 非法语言
        source = detection["lang"]  # 回退识别结果
    if target not in LANG_IDS:  # 非法目标
        target = "en" if source != "en" else "zh"  # 默认翻成英文
    sentences = [s for s in re.split(r"(?<=[.!?。！？；;])\s*", text) if s.strip()]  # 句子切分（保留句末标点）
    if not sentences:  # 无句子（例如只有一个词）
        sentences = [text]  # 整段当作一句
    pieces = []  # 译文片段
    details = []  # 每句的明细
    for sentence in sentences:  # 逐句翻译
        piece = translate_sentence(sentence, source, target)  # 单句翻译
        pieces.append(piece["text"])  # 收集译文
        details.append({"src": sentence.strip(), "dst": piece["text"], "method": piece["method"],
                        "confidence": piece["confidence"], "phrase_id": piece["phrase_id"]})
    translation = " ".join(pieces) if target in ("en", "ko") else "".join(pieces)  # 按目标语言拼接
    confidence = round(sum(d["confidence"] for d in details) / len(details), 3)  # 平均置信度
    phrase_ids = [d["phrase_id"] for d in details if d["phrase_id"]]  # 命中的短语 id
    return {
        "translation": translation,  # 译文
        "source_lang": source,  # 源语言
        "target_lang": target,  # 目标语言
        "detected": detection["lang"],  # 识别结果
        "probabilities": detection["probabilities"],  # 概率分布
        "scripts": detection["scripts"],  # 脚本统计
        "confidence": confidence,  # 平均置信度
        "method": details[0]["method"] if len(details) == 1 else "mixed",  # 整体方法
        "sentences": details,  # 逐句明细
        "phrase_ids": phrase_ids,  # 命中短语
        "source_tokens": surface_tokens(text)[:28],  # 源 token（用于对齐）
        "target_tokens": surface_tokens(translation)[:28],  # 目标 token
        "alignment": attention_alignment(surface_tokens(text)[:14], surface_tokens(translation)[:14], source, target),
        # 注意力矩阵
        "unknown": sorted(set(sum([d.get("unknown", []) for d in details], [])))[:12],  # 未收录词
    }


# ---------------------------------------------------------------------------
# 五、注意力对齐（可解释的 softmax 注意力）
# ---------------------------------------------------------------------------


def _char_embedding(token):
    """用字符哈希构造一个 12 维稀疏向量，使“字形相近”的 token 距离更近。"""
    dim = 12  # 向量维度（足够小，便于解释）
    vec = [0.0] * dim  # 初始化
    for ch in token:  # 逐字符
        vec[ord(ch) % dim] += 1.0  # 哈希到某一维（确定性）
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0  # L2 范数
    return [v / norm for v in vec]  # 归一化


def _cosine(a, b):
    """余弦相似度：衡量两个 embedding 的方向一致性。"""
    if not a or not b:  # 空向量
        return 0.0  # 相似度 0
    return sum(x * y for x, y in zip(a, b))  # 归一化向量点积即余弦


def _anchor(src_token, tgt_token, source, target):
    """词典锚点：源 token 与目标 token 是否在词典里互为翻译（真实的词对齐证据）。"""
    row = DICT_INDEX[source].get(src_token.lower())  # 查源词条
    if row is None:  # 不在词典
        return 0.0  # 无锚点
    wanted = row[target].lower()  # 目标词
    if not wanted:  # 空
        return 0.0  # 无锚点
    if wanted in tgt_token.lower() or tgt_token.lower() in wanted:  # 互相包含即认为对齐
        return 1.0  # 强锚点
    return 0.0  # 无锚点


def attention_alignment(src_tokens, tgt_tokens, source, target):
    """计算源→目标 token 的注意力权重矩阵。

    打分 = 1.6 × 词典锚点 + 0.9 × 位置核 + 0.5 × 字符相似度
    位置核用指数函数衰减：离“按比例对应”的位置越远，权重越小；
    最后对每个源 token 做 softmax，得到一行概率分布——这正是注意力机制的做法。
    """
    if not src_tokens or not tgt_tokens:  # 任一为空
        return {"rows": src_tokens, "cols": tgt_tokens, "weights": []}  # 返回空矩阵
    n, m = len(src_tokens), len(tgt_tokens)  # 行列数
    weights = []  # 结果矩阵
    for i, src in enumerate(src_tokens):  # 每个源 token
        scores = []  # 打分
        for j, tgt in enumerate(tgt_tokens):  # 每个目标 token
            positional = math.exp(-6.0 * abs(i / float(max(1, n - 1)) - j / float(max(1, m - 1))))  # 位置核
            sim = _cosine(_char_embedding(src), _char_embedding(tgt))  # 字符相似度
            scores.append(1.6 * _anchor(src, tgt, source, target) + 0.9 * positional + 0.5 * sim)  # 综合打分
        peak = max(scores)  # 数值稳定
        exps = [math.exp(s - peak) for s in scores]  # softmax 分子
        total = sum(exps) or 1.0  # 分母
        weights.append([round(e / total, 4) for e in exps])  # 归一化一行
    return {"rows": src_tokens, "cols": tgt_tokens, "weights": weights}  # 返回矩阵


# ---------------------------------------------------------------------------
# 六、路由
# ---------------------------------------------------------------------------


def _store():
    """取共享数据仓库。"""
    return current_app.extensions["store"]  # Store 实例


def _current_user():
    """解析当前用户（Bearer 或 Cookie），游客返回 None。"""
    header = request.headers.get("Authorization", "")  # 请求头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token", "")  # 取令牌
    return _store().get_session_user(token) if token else None  # 查询会话


@bp.get("/engine/languages")
def languages():
    """返回支持的语言（含语音合成代码）与分类列表。"""
    return jsonify({"ok": True, "data": {"languages": LANGUAGES, "categories": CATEGORIES, "phrase_count": len(PHRASES),
                                         "dict_count": len(DICT_ROWS)}})


@bp.get("/engine/phrases")
def phrases():
    """短语本：可按分类过滤，按语言返回四语对照。"""
    cat = request.args.get("category") or ""  # 分类过滤
    keyword = (request.args.get("q") or "").strip()  # 关键词过滤
    items = []  # 结果
    for p in PHRASES:  # 遍历短语
        if cat and p["cat"] != cat:  # 分类不符
            continue  # 跳过
        if keyword and keyword.lower() not in " ".join([p[l] for l in LANG_IDS]).lower():  # 关键词不符
            continue  # 跳过
        items.append({
            "id": p["id"], "cat": p["cat"],  # 基本信息
            "cat_en": CATEGORY_INDEX.get(p["cat"], {}).get("en", p["cat"]),  # 分类英文
            "cat_zh": CATEGORY_INDEX.get(p["cat"], {}).get("zh", p["cat"]),  # 分类中文
            "zh": p["zh"], "en": p["en"], "ja": p["ja"], "ko": p["ko"],  # 四语文本
        })
    return jsonify({"ok": True, "data": {"items": items, "total": len(items), "categories": CATEGORIES}})  # 统一响应


@bp.post("/engine/translate")
def translate():
    """翻译接口：支持 auto 语言识别、双向对话与历史保存。"""
    data = request.get_json(silent=True) or {}  # 解析请求体
    text = (data.get("text") or "").strip()  # 原文
    if not text:  # 空文本
        return jsonify({"ok": False, "error": "text required"}), 400  # 400
    if len(text) > 2000:  # 体积限制
        return jsonify({"ok": False, "error": "text too long (max 2000 chars)"}), 413  # 413
    source = data.get("source") or "auto"  # 源语言
    target = data.get("target") or "en"  # 目标语言
    result = translate_text(text, source, target)  # 翻译
    if result is None:  # 兜底
        return jsonify({"ok": False, "error": "nothing to translate"}), 400  # 400
    result["text"] = text  # 回显原文
    result["mode"] = data.get("mode") or "single"  # 模式：单句 / 对话
    user = _current_user()  # 当前用户
    if user:  # 登录用户记录历史
        _store().add_record(user["id"], "translation", {
            "text": text[:400],  # 原文（截断）
            "translation": result["translation"][:400],  # 译文
            "source": result["source_lang"], "target": result["target_lang"],  # 方向
            "method": result["method"], "confidence": result["confidence"],  # 方法与置信度
            "mode": result["mode"],  # 模式
        })
        _store().log(user["username"], "translate",
                     {"src": result["source_lang"], "dst": result["target_lang"], "method": result["method"]})  # 审计
    return jsonify({"ok": True, "data": result})  # 返回


@bp.post("/engine/detect")
def detect():
    """语言识别接口：返回概率分布与脚本统计。"""
    data = request.get_json(silent=True) or {}  # 请求体
    text = (data.get("text") or "").strip()  # 文本
    if not text:  # 空文本
        return jsonify({"ok": False, "error": "text required"}), 400  # 400
    detection = detect_language(text)  # 识别
    return jsonify({"ok": True, "data": {"lang": detection["lang"], "probabilities": detection["probabilities"],
                                         "scripts": detection["scripts"], "tokens": surface_tokens(text)[:40]}})


@bp.get("/engine/history")
def history():
    """返回当前用户的翻译历史（最新在前）。"""
    user = _current_user()  # 当前用户
    if user is None:  # 游客
        return jsonify({"ok": True, "data": {"items": [], "guest": True}})  # 空
    records = _store().list_records(user_id=user["id"], kind="translation", limit=30)  # 查询
    items = []  # 结果
    for r in records:  # 遍历
        p = r.get("payload") or {}  # 载荷
        items.append({"id": r["id"], "at": r["created_at"], "text": p.get("text"), "translation": p.get("translation"),
                      "source": p.get("source"), "target": p.get("target"), "method": p.get("method"),
                      "confidence": p.get("confidence")})  # 组装
    return jsonify({"ok": True, "data": {"items": items, "guest": False}})  # 返回
