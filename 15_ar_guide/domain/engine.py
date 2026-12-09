# -*- coding: utf-8 -*-
"""domain/engine.py —— “历史景点 AR 讲解员”的业务大脑。

真实场景：
    游客举起手机对着景点拍一张照片，希望马上知道“这是什么、有什么故事、哪句诗写的是它”。
    本项目把这件事拆成三步：图像特征提取 → 图像分类 → 内容讲解（AR 叠加卡 + 语音）。

用到的 AI / 算法（课程知识点映射）：
1. 图像特征工程：24 维 RGB 颜色直方图 + 亮度 + 边缘密度 + 主色。
   直方图能抗平移旋转，是传统图像检索最经典的描述子；
2. 卷积与池化演示：用 core.mini_ai 的 conv2d / max_pool2d 对 16×16 缩略图做
   垂直边缘、水平边缘、斑点三种卷积核，再 2×2 最大池化，得到“机器看到了什么边缘”；
3. KNN 分类：每个景点在特征空间里放 6 个模板向量，用加权 K 近邻投票决定“是哪一处景点”；
4. 余弦相似度：在颜色直方图上单独算相似度，作为置信度的第二个来源与可解释证据；
5. 低置信拒识：最高票不足阈值时明确提示“没认出来”，而不是硬猜——这是实际产品必须的行为。

工程约定：
- 全部离线；景点资料、诗词、讲解词都内置在代码里；
- 返回字段成对提供 *_en / *_zh；
- 统一响应 {"ok": True, "data": ...}。
"""

# ---------------------------------------------------------------- 标准库与共享库
import math  # 归一化与对数运算
import random  # 生成模板向量时的固定种子随机抖动
import time  # 记录识别耗时（延迟是真实体验指标）
from flask import Blueprint, request, jsonify, current_app  # Flask 蓝图与请求对象

from core.mini_ai import conv2d, max_pool2d, knn_predict, euclidean  # 卷积 / 池化 / KNN / 距离
from core.ai_logic import cosine  # 余弦相似度

bp = Blueprint("ar_guide_engine", __name__)  # 蓝图（挂到 /api 下）

# ---------------------------------------------------------------------------
# 一、景点知识库（全部内置，离线可用）
# ---------------------------------------------------------------------------
# 每个景点包含：名称、年代、位置、色板（用于生成示例图与模板向量）、纹理类型、
# 故事、诗词、典故、讲解词。文本都写成中英双语，前端按语言切换。
LANDMARKS = [  # 五个杭州景点
    {
        "id": "leifeng",  # 唯一 id
        "name_en": "Leifeng Pagoda", "name_zh": "雷峰塔",  # 名称
        "era_en": "Built 977 AD · Northern Song", "era_zh": "始建于公元 977 年 · 北宋",  # 年代
        "location_en": "South shore of West Lake, Xihu District", "location_zh": "西湖区 · 西湖南岸夕照山",  # 位置
        "tags": ["pagoda", "west-lake", "legend"],  # 标签
        "palette": [196, 128, 58],  # 主色板（砖红偏金）
        "texture": "pagoda",  # 纹理类型：竖向塔身
        "story_en": "Leifeng Pagoda was raised in 977 by King Qian Chu of Wuyue to celebrate the birth of a son. "
                    "The original brick-and-timber tower collapsed in 1924; the present structure, opened in 2002, "
                    "stands on the ruins and a glass floor lets visitors see the thousand-year-old foundation.",
        "story_zh": "雷峰塔由吴越国王钱俶于 977 年为庆贺得子而建。原塔为砖木结构，1924 年倒塌；"
                    "2002 年在遗址上重建的新塔对外开放，塔内保留玻璃地板，可以俯看千年地宫遗址。",
        "poem": {  # 诗词
            "title_en": "Late Lotus at Jingci Temple", "title_zh": "晓出净慈寺送林子方",
            "author_en": "Yang Wanli · Southern Song", "author_zh": "杨万里 · 南宋",
            "lines_en": ["After all it is June on West Lake,", "the view differs from any other season:",
                         "lotus leaves stretch to the sky in endless green,",
                         "lotus flowers glow in the sun, a different red."],
            "lines_zh": ["毕竟西湖六月中，", "风光不与四时同。", "接天莲叶无穷碧，", "映日荷花别样红。"],
        },
        "anecdotes": [  # 历史典故
            {"en": "The White Snake legend ends here: Lady White is imprisoned beneath this pagoda by the monk Fahai.",
             "zh": "《白蛇传》的结局就发生在这里：白娘子被法海镇于雷峰塔下。"},
            {"en": "The 1924 collapse was blamed on superstition and looting; bricks had been taken for charms.",
             "zh": "1924 年倒塌与民间“拆塔砖辟邪”的盗砖行为有关，砖块被大量取走。"},
            {"en": "The ruin is called 'Leifeng Ruins'; the underground palace held a silver gilded relic stupa.",
             "zh": "遗址称“雷峰塔遗址”，地宫中出土了银鎏金阿育王塔等文物。"},
        ],
        "narration_en": "You are looking at Leifeng Pagoda, the pagoda of the White Snake. It rose here in 977 and "
                        "fell in 1924; the tower you see is a 2002 reconstruction built over the original foundation. "
                        "Look at the south shore of West Lake at sunset — this is the scene of the 'Leifeng sunset'.",
        "narration_zh": "你看到的是雷峰塔，也就是《白蛇传》里的那座塔。它建于 977 年，1924 年倒塌，"
                        "现在这座是 2002 年在原址地宫之上重建的。傍晚从西湖南岸看过来，就是著名的“雷峰夕照”。",
    },
    {
        "id": "lingyin",  # 灵隐寺
        "name_en": "Lingyin Temple", "name_zh": "灵隐寺",
        "era_en": "Founded 328 AD · Eastern Jin", "era_zh": "始建于公元 328 年 · 东晋",
        "location_en": "North-west of West Lake, at the foot of Lingyin Hill", "location_zh": "西湖西北 · 灵隐山麓",
        "tags": ["temple", "buddhism", "stone-grottoes"],
        "palette": [46, 92, 64],  # 主色：深绿（山林）
        "texture": "temple",  # 纹理：殿宇与树影
        "story_en": "Lingyin means 'soul's retreat'. The Indian monk Hui Li founded it in 328, saying the hill "
                    "looked like a small peak that had flown in from India — hence the name Feilai Feng, "
                    "'the peak that flew here', whose cliffs carry 300+ Yuan-dynasty Buddhist carvings.",
        "story_zh": "灵隐意为“仙灵所隐”。印度僧人慧理于 328 年创建此寺，说这座山像天竺飞来的小峰，"
                    "所以叫“飞来峰”；峰下崖壁保存着 300 多尊元代石窟造像。",
        "poem": {
            "title_en": "Lingyin Temple", "title_zh": "灵隐寺",
            "author_en": "Song Zhiwen · Tang", "author_zh": "宋之问 · 唐",
            "lines_en": ["The vulture ridge rises steep and high,", "the dragon palace locks in silence.",
                         "From the tower one sees the sea sun rise,", "the gate faces the Qiantang tide."],
            "lines_zh": ["鹫岭郁岧峣，", "龙宫锁寂寥。", "楼观沧海日，", "门对浙江潮。"],
        },
        "anecdotes": [
            {"en": "Feilai Feng's carvings mix Tibetan and Han styles — evidence of 13th-century cultural exchange.",
             "zh": "飞来峰造像兼具藏传与汉式风格，是 13 世纪文化交流的实证。"},
            {"en": "The temple once housed 3,000 monks; today it is one of the ten great Chan temples of China.",
             "zh": "鼎盛时寺中僧众三千，如今是中国禅宗十大古刹之一。"},
            {"en": "The 'cold spring' beside it was praised by Bai Juyi in a prose essay carved at the site.",
             "zh": "寺旁冷泉曾被白居易写入《冷泉亭记》，文与景同存。"},
        ],
        "narration_en": "This is Lingyin Temple, founded in 328 by the monk Hui Li. The cliffs in front of you are "
                        "Feilai Feng, 'the peak that flew here', carved with more than three hundred Buddhist figures. "
                        "Listen to the cold spring: poets have written about this sound for a thousand years.",
        "narration_zh": "这里是灵隐寺，328 年由慧理和尚创建。你面前的崖壁就是飞来峰，上面刻着三百多尊佛像。"
                        "听一听冷泉的水声——这个声音已经被诗人写了一千多年。",
    },
    {
        "id": "broken_bridge",  # 断桥
        "name_en": "Broken Bridge (Duanqiao)", "name_zh": "西湖断桥",
        "era_en": "Tang dynasty origin · rebuilt many times", "era_zh": "始于唐代 · 历代重修",
        "location_en": "White Causeway, north-east corner of West Lake", "location_zh": "西湖北端 · 白堤东头",
        "tags": ["bridge", "legend", "snow"],
        "palette": [126, 174, 196],  # 主色：青蓝（湖水与天）
        "texture": "bridge",  # 纹理：水平线 + 拱桥
        "story_en": "Duanqiao is where the White Causeway meets the shore. Its name comes from the 'broken bridge "
                    "in lingering snow' — after snowfall the sun melts one half of the bridge first, so from afar "
                    "it looks as if the bridge were broken. It is also where the White Snake legend begins: "
                    "the immortal meets Xu Xian here while borrowing an umbrella.",
        "story_zh": "断桥是白堤的起点。名字来自“断桥残雪”：雪后向阳一侧先融，从远处看去桥像断了一样。"
                    "这里也是《白蛇传》的开场——白娘子在桥上借伞与许仙相遇。",
        "poem": {
            "title_en": "Drinking on the Lake, First Clear Day", "title_zh": "饮湖上初晴后雨",
            "author_en": "Su Shi · Northern Song", "author_zh": "苏轼 · 北宋",
            "lines_en": ["The water glitters, fine on a clear day;", "the hills are misty, wondrous in rain.",
                         "If West Lake were Lady Xizi,", "light or heavy make-up both would suit her."],
            "lines_zh": ["水光潋滟晴方好，", "山色空蒙雨亦奇。", "欲把西湖比西子，", "淡妆浓抹总相宜。"],
        },
        "anecdotes": [
            {"en": "'Broken' never meant ruined: it describes the visual illusion of melting snow.",
             "zh": "“断桥”并不是断掉的桥，而是雪后残雪造成的视觉错觉。"},
            {"en": "The bridge appears on the 1-yuan note's reverse side, with the Three Pools.",
             "zh": "第五套人民币 1 元纸币背面就印着断桥与三潭印月。"},
            {"en": "In the legend, the umbrella lent here is returned the next day — and the story begins.",
             "zh": "传说中许仙次日还伞，故事由此展开。"},
        ],
        "narration_en": "You are standing on Broken Bridge at the north end of West Lake. It is not broken: after "
                        "snow, one side melts first and the bridge looks snapped in half. Su Shi compared the lake "
                        "to a beauty — and this is where the White Snake story begins.",
        "narration_zh": "你站在西湖北端的断桥上。桥并没有断：雪后一半先融，远看像断了一截。"
                        "苏轼把西湖比作美人西子，而《白蛇传》的故事就从这座桥开始。",
    },
    {
        "id": "liuhe",  # 六和塔
        "name_en": "Liuhe Pagoda", "name_zh": "六和塔",
        "era_en": "Built 970 AD · Northern Song", "era_zh": "始建于公元 970 年 · 北宋",
        "location_en": "Yuelun Hill, south bank of the Qiantang River", "location_zh": "钱塘江北岸 · 月轮山",
        "tags": ["pagoda", "qiantang-tide", "wood-structure"],
        "palette": [122, 112, 96],  # 主色：石灰褐
        "texture": "tower",  # 纹理：高塔横向层檐
        "story_en": "Liuhe means 'six harmonies'. The pagoda was built in 970 to calm the Qiantang tide, which "
                    "drowned farmland every autumn. Its 60-metre brick core is wrapped in thirteen wooden eaves; "
                    "inside, a spiral staircase of 104 steps climbs to a view over the river and the bridge.",
        "story_zh": "“六和”取“六种和谐”之意。970 年为镇钱塘江潮而建，江潮每年秋季毁坏农田。"
                    "塔身砖砌高约 60 米，外檐十三层木构；塔内 104 级螺旋石阶可登顶俯瞰钱塘江与大桥。",
        "poem": {
            "title_en": "Watching the Tide on the 15th of the Eighth Month", "title_zh": "八月十五日看潮",
            "author_en": "Su Shi · Northern Song", "author_zh": "苏轼 · 北宋",
            "lines_en": ["Tell the gatekeepers not to lock the doors tonight —",
                         "let the tide roll on under the moon."],
            "lines_zh": ["寄语重门休上钥，", "夜潮流向月中看。"],
        },
        "anecdotes": [
            {"en": "Each of the thirteen eaves has its own wind bell; the sound is the 'six harmonies' in one chord.",
             "zh": "十三层檐角各挂风铃，风过时铃声合成“六和”之音。"},
            {"en": "The pagoda has survived fires, war and floods; the Yuan, Ming and Qing all repaired it.",
             "zh": "历代火灾、战乱、洪水不断，元明清均有重修。"},
            {"en": "The Qiantang bore is the world's largest tidal bore; the pagoda is the classic viewpoint.",
             "zh": "钱塘江大潮是世界最大的涌潮，六和塔是最经典的观潮点。"},
        ],
        "narration_en": "This is Liuhe Pagoda, built in 970 to tame the Qiantang tide. Thirteen wooden eaves wrap a "
                        "brick core; 104 steps lead to the top. In the ninth lunar month the bore races past below — "
                        "this is the oldest viewing platform for it.",
        "narration_zh": "这是六和塔，970 年为镇钱塘江潮而建。十三层木檐包着砖砌塔身，塔内 104 级台阶直通塔顶。"
                        "农历八月大潮从脚下奔过，这里是最古老的观潮点。",
    },
    {
        "id": "yuefei",  # 岳王庙
        "name_en": "Yue Fei Temple", "name_zh": "岳王庙",
        "era_en": "Built 1221 AD · Southern Song", "era_zh": "始建于公元 1221 年 · 南宋",
        "location_en": "North shore of West Lake, at the foot of Qixia Hill", "location_zh": "西湖北岸 · 栖霞岭下",
        "tags": ["shrine", "history", "song-dynasty"],
        "palette": [150, 52, 42],  # 主色：朱红（庙墙）
        "texture": "shrine",  # 纹理：红墙 + 屋檐
        "story_en": "The temple honours Yue Fei, the Southern Song general executed in 1142 after being recalled "
                    "from the front. His tomb sits behind the hall, guarded by four iron kneeling figures of the "
                    "officials accused of betraying him. 'Man Jiang Hong', attributed to him, is carved on steles.",
        "story_zh": "岳王庙纪念南宋名将岳飞：1142 年他被十二道金牌召回后遇害。殿后是岳飞墓，"
                    "墓前跪着四个铁铸的诬陷者像。相传为他所作的《满江红》刻在碑廊上。",
        "poem": {
            "title_en": "Man Jiang Hong (excerpt)", "title_zh": "满江红（节选）",
            "author_en": "Yue Fei · Southern Song", "author_zh": "岳飞 · 南宋",
            "lines_en": ["My hair bristles with rage beneath my cap,", "leaning on the rail, the drizzling rain stops.",
                         "Lift my eyes, look to the sky and roar —", "thirty years of merit turn to dust and earth."],
            "lines_zh": ["怒发冲冠，凭栏处、潇潇雨歇。", "抬望眼，仰天长啸，", "三十功名尘与土，", "八千里路云和月。"],
        },
        "anecdotes": [
            {"en": "The four kneeling iron statues have been recast many times — visitors kept damaging them.",
             "zh": "墓前四尊铁跪像多次重铸，因为游客不断捶打。"},
            {"en": "Yue Fei's back is said to have been tattooed with 'serve the country with loyalty'.",
             "zh": "相传岳飞背上刺有“尽忠报国”四字。"},
            {"en": "The temple was rebuilt in 1221, 79 years after his death, and repaired in every dynasty since.",
             "zh": "岳飞遇害 79 年后的 1221 年建庙，此后历代重修。"},
        ],
        "narration_en": "This is the Yue Fei Temple, built in 1221 for the general executed in 1142. Behind the hall "
                        "lies his tomb, with four iron kneeling traitors in front of it. The poem on the steles, "
                        "'Man Jiang Hong', is the voice of a soldier who lost his country.",
        "narration_zh": "这里是岳王庙，1221 年为 1142 年遇害的名将岳飞而建。殿后是岳飞墓，墓前跪着四个铁铸的诬陷者。"
                        "碑廊上刻着《满江红》——那是一个失去国家的军人的声音。",
    },
]  # 景点列表结束

TEXTURE_KERNELS = {  # 三种卷积核（演示 CNN 的前两层）
    "vertical": [[-1, 0, 1], [-1, 0, 1], [-1, 0, 1]],  # 垂直边缘检测（Sobel 简化）
    "horizontal": [[-1, -1, -1], [0, 0, 0], [1, 1, 1]],  # 水平边缘检测
    "blob": [[0, 1, 0], [1, -4, 1], [0, 1, 0]],  # 斑点/拉普拉斯（检测明暗突变）
}  # 卷积核结束

HIST_BINS = 8  # 每个颜色通道分 8 个桶
FEATURE_DIM = HIST_BINS * 3 + 2 + 3 + 6  # 24 直方图 + 亮度/边缘 + 主色 + 6 个卷积统计
CONFIDENCE_FLOOR = 0.45  # 低于此值视为“认不出来”
PALETTE_GAP_LIMIT = 120  # 主色与所有景点签名的最小距离上限（RGB 欧氏距离）


# ---------------------------------------------------------------------------
# 二、特征工具
# ---------------------------------------------------------------------------

def _shade(rgb, factor):  # 模拟“不同光照”下的主色漂移
    """factor>0 提亮（向白色插值），factor<0 压暗（乘系数），与前端 canvas 的明暗处理一致。"""
    out = []  # 结果通道
    for channel in rgb:  # 逐通道
        if factor >= 0:  # 提亮
            out.append(min(255, int(round(channel + (255 - channel) * factor))))  # 向 255 插值
        else:  # 压暗
            out.append(max(0, int(round(channel * (1 + factor)))))  # 乘系数
    return out  # 返回新颜色


def _histogram_from_color(rgb, spread=0.55, seed=0):  # 由主色生成“像照片一样”的直方图
    """把单一颜色扩散成 8×3 桶的直方图，模拟真实照片里同一物体的明暗变化。"""
    rnd = random.Random(seed)  # 固定种子，模板向量可复现
    hist = []  # 结果（长度 24）
    for channel in range(3):  # 依次处理 R/G/B
        value = rgb[channel] / 255.0  # 归一化到 0~1
        center = min(HIST_BINS - 1, int(value * HIST_BINS))  # 主色落在哪个桶
        bins = [0.0] * HIST_BINS  # 该通道的 8 个桶
        for k in range(HIST_BINS):  # 遍历桶
            distance = abs(k - center) / float(HIST_BINS)  # 与主色桶的距离
            weight = math.exp(-(distance ** 2) / (2 * spread ** 2))  # 高斯权重：离主色越近越高
            bins[k] = max(0.0, weight + rnd.gauss(0, 0.05))  # 加一点噪声，避免模板完全一样
        total = sum(bins) or 1.0  # 归一化分母
        hist.extend([round(b / total, 4) for b in bins])  # 归一化后拼进总直方图
    return hist  # 返回 24 维


def _thumb_from_texture(texture, base, seed=0, size=16):  # 由纹理类型生成 16×16 灰度缩略图
    """用几何图案模拟该景点的边缘结构，供卷积层使用（离线、确定性）。"""
    rnd = random.Random(seed)  # 固定种子
    base_luma = (0.299 * base[0] + 0.587 * base[1] + 0.114 * base[2]) / 255.0  # 主色的灰度亮度
    grid = [[base_luma for _ in range(size)] for _ in range(size)]  # 先铺底色
    for y in range(size):  # 逐行绘制
        for x in range(size):  # 逐列绘制
            value = base_luma  # 默认底色
            if texture == "pagoda":  # 塔：竖直条纹 + 顶部收窄
                stripe = 0.32 if (x % 3 == 0) else 0.0  # 每三列一条亮线
                taper = 0.22 if (abs(x - size / 2) < (size / 2) * (y / size)) else -0.18  # 塔身收窄
                value = base_luma + stripe + taper
            elif texture == "temple":  # 寺：随机灯笼斑点 + 横向屋檐
                value = base_luma + (0.3 if rnd.random() > 0.82 else 0.0) - (0.2 if y % 5 == 0 else 0.0)
            elif texture == "bridge":  # 桥：水平线 + 中央拱形
                arch = abs(y - (size - 1 - x * 0.8)) < 2  # 斜向拱线
                value = base_luma + (0.28 if arch else 0.0) + (0.12 if y > size * 0.7 else -0.08)
            elif texture == "tower":  # 塔：密集横向檐口
                value = base_luma + (0.3 if y % 2 == 0 else -0.12) + (0.15 if abs(x - size / 2) < 3 else 0.0)
            else:  # 庙：红墙 + 竖向门洞
                value = base_luma + (0.25 if y < 4 else 0.0) - (0.25 if abs(x - size / 2) < 2 and y > 6 else 0.0)
            grid[y][x] = min(1.0, max(0.0, value + rnd.gauss(0, 0.03)))  # 加噪声并夹到 0~1
    return grid  # 返回 16×16 灰度矩阵


def _conv_features(thumb):  # 卷积 + 池化 + 统计
    """返回 (6 维统计特征, 可视化用的三张池化特征图)。"""
    if not thumb or len(thumb) < 4:  # 缩略图缺失
        return [0.0] * 6, []  # 返回零特征
    maps = []  # 池化后的特征图列表
    stats = []  # 统计特征
    for name, kernel in TEXTURE_KERNELS.items():  # 三种卷积核各跑一次
        feature = conv2d(thumb, kernel)  # 卷积（valid padding）
        pooled = max_pool2d(feature, size=2, stride=2)  # 2×2 最大池化下采样
        flat = [v for row in pooled for v in row]  # 拉平便于统计
        if not flat:  # 尺寸不足
            stats.extend([0.0, 0.0])  # 补零
            continue  # 继续下一个核
        mean_v = sum(flat) / len(flat)  # 均值：整体响应强度
        std_v = math.sqrt(sum((v - mean_v) ** 2 for v in flat) / len(flat))  # 标准差：响应的离散程度
        stats.extend([round(mean_v, 4), round(std_v, 4)])  # 每张图 2 个统计量
        peak = max(abs(v) for v in flat) or 1.0  # 归一化峰值（用于可视化）
        maps.append({"name": name, "shape": [len(pooled), len(pooled[0]) if pooled else 0],
                     "values": [[round(v / peak, 3) for v in row] for row in pooled]})  # 归一化到 -1~1 便于画图
    return stats, maps  # 返回统计与可视化数据


def _build_vector(hist, brightness, edge, dominant, conv_stats):  # 拼装最终特征向量
    """特征向量按“块”加权拼装：颜色直方图 1.0、主色 0.5、亮度/边缘/卷积统计 0.3。

    为什么要按块归一化再加权，而不是把 35 个数字直接 L2 归一化：
    不同特征量纲差别很大（卷积响应动辄 0.3，边缘密度只有 0.01），
    直接整体归一化会让“卷积块”大的模板把颜色证据压过去，导致分类漂移。
    分块单位化后再乘权重，等于人为定义了一个有物理意义的距离度量。
    """
    hist_block = _l2(hist[:24])  # 颜色块单位化（权重 1.0）
    dominant_block = _l2([c / 255.0 for c in dominant])  # 主色块单位化（权重 1.0，颜色最稳定）
    context_block = _l2([float(brightness), float(edge)] + list(conv_stats[:6]))  # 亮度/边缘/卷积块（权重 0.2）
    vector = list(hist_block)  # 先放颜色块
    vector += [v * 1.0 for v in dominant_block]  # 再放主色块
    vector += [v * 0.2 for v in context_block]  # 最后放上下文块
    return vector  # 长度 24 + 3 + 8


def _l2(vec):  # L2 归一化
    """把向量缩放到单位长度，避免尺度差异主导距离计算。"""
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0  # 计算模长
    return [v / norm for v in vec]  # 返回单位向量


# ---------------------------------------------------------------------------
# 三、模板库（每个景点 6 个模板向量）
# ---------------------------------------------------------------------------
def _build_gallery():  # 构建 KNN 的“训练集”
    """对每个景点生成 6 个扰动模板，模拟不同光线/角度下的同一景点。

    关键设计：模板不只是“主色不变”，而是按 6 档光照整体提亮或压暗。
    因为同一座塔在正午和黄昏拍出来，颜色直方图的峰位会整体平移；
    如果模板只有原色，模型就会把“偏亮/偏暗的同一景点”误判成别的景点。
    """
    lighting = [-0.28, -0.18, -0.06, 0.0, 0.12, 0.24]  # 六档模拟光照
    gallery_vectors = []  # 特征向量列表
    gallery_labels = []  # 对应标签（景点 id）
    for index, landmark in enumerate(LANDMARKS):  # 遍历景点
        for variant in range(6):  # 每个景点 6 个模板
            rnd = random.Random(index * 100 + variant)  # 固定种子，结果可复现
            lit = _shade(landmark["palette"], lighting[variant])  # 按光照档位调整主色
            jittered = [min(255, max(0, int(c + rnd.gauss(0, 6)))) for c in lit]  # 再加一点传感器噪声
            hist = _histogram_from_color(jittered, spread=0.10 + 0.02 * variant,
                                         seed=index * 10 + variant)  # 直方图（窄峰，接近实拍）
            thumb = _thumb_from_texture(landmark["texture"], jittered, seed=variant * 7 + index)  # 缩略图
            conv_stats, _ = _conv_features(thumb)  # 卷积统计
            brightness = round((0.299 * jittered[0] + 0.587 * jittered[1] + 0.114 * jittered[2]) / 255.0, 4)  # 亮度
            edge = round(max(0.004, 0.012 + 0.004 * variant + rnd.gauss(0, 0.002)), 4)  # 边缘密度（实拍/截图都很低）
            vector = _build_vector(hist, brightness, edge, jittered, conv_stats)  # 组装
            gallery_vectors.append(_l2(vector))  # 归一化后入库
            gallery_labels.append(landmark["id"])  # 记录标签
    return gallery_vectors, gallery_labels  # 返回训练集


GALLERY_VECTORS, GALLERY_LABELS = _build_gallery()  # 模块加载时构建一次


# ---------------------------------------------------------------------------
# 四、识别主流程
# ---------------------------------------------------------------------------
def _validate_features(payload):  # 校验前端上传的特征
    """返回 (hist24, brightness, edge, dominant, thumb) 或抛 ValueError。"""
    hist = payload.get("histogram") or []  # 24 维直方图
    if not isinstance(hist, list) or len(hist) != HIST_BINS * 3:  # 长度必须为 24
        raise ValueError("histogram must contain %d values" % (HIST_BINS * 3))  # 抛出可读错误
    hist = [max(0.0, float(v)) for v in hist]  # 转浮点并夹掉负数
    # 按通道分别归一化：保证每个通道的 8 个桶之和为 1（与模板库生成方式完全一致，
    # 否则尺度不同会让直方图在距离计算中被其它特征“压过”，识别结果就会漂移到某个类别）
    for channel in range(3):  # 依次处理 R/G/B
        start = channel * HIST_BINS  # 该通道起始下标
        channel_sum = sum(hist[start:start + HIST_BINS]) or 1.0  # 该通道总量
        for k in range(HIST_BINS):  # 逐桶
            hist[start + k] = round(hist[start + k] / channel_sum, 5)  # 归一化
    brightness = float(payload.get("brightness") or 0.0)  # 亮度
    edge = float(payload.get("edge_density") or 0.0)  # 边缘密度
    dominant = payload.get("dominant") or [0, 0, 0]  # 主色
    if len(dominant) != 3:  # 主色必须是三元组
        raise ValueError("dominant color must be [r,g,b]")  # 抛出错误
    dominant = [max(0, min(255, int(round(float(c))))) for c in dominant]  # 夹到 0~255
    thumb = payload.get("thumb") or []  # 16×16 灰度缩略图
    if thumb and (not isinstance(thumb, list) or len(thumb) != 16):  # 必须是 16 行
        raise ValueError("thumb must be a 16x16 matrix")  # 抛出错误
    thumb = [[max(0.0, min(1.0, float(v))) for v in row] for row in thumb] if thumb else []  # 夹到 0~1
    if brightness > 1.0:  # 允许 0~255 输入
        brightness = brightness / 255.0  # 归一化
    if edge > 1.0:  # 允许百分数输入
        edge = edge / 100.0  # 归一化
    return hist, brightness, edge, dominant, thumb  # 返回校验结果


def recognize(payload):  # 识别入口
    """返回 top3、特征、卷积可视化与解释文本。"""
    started = time.time()  # 计时起点
    hist, brightness, edge, dominant, thumb = _validate_features(payload)  # 校验与解析
    conv_stats, conv_maps = _conv_features(thumb)  # 卷积 + 池化
    vector = _l2(_build_vector(hist, brightness, edge, dominant, conv_stats))  # 查询向量
    label, neighbors = knn_predict(GALLERY_VECTORS, GALLERY_LABELS, vector, k=3, weighted=True)  # 加权 KNN
    # 把邻居权重按景点累加，得到每个景点的“票数占比”，这比只看第一名更有解释力
    votes = {}  # 景点 -> 权重和
    for item in neighbors:  # 遍历 3 个最近邻
        weight = 1.0 / (item["distance"] + 1e-6)  # 距离越近权重越大
        votes[item["label"]] = votes.get(item["label"], 0.0) + weight  # 累加
    total_votes = sum(votes.values()) or 1.0  # 归一化分母
    # 余弦相似度：单独在 24 维颜色直方图上算，作为第二个可解释证据
    cosines = {}  # 景点 -> 最大余弦相似度
    for index, landmark in enumerate(LANDMARKS):  # 遍历景点
        best = 0.0  # 该景点的最好相似度
        for position, gallery_label in enumerate(GALLERY_LABELS):  # 遍历模板
            if gallery_label != landmark["id"]:  # 只看同类模板
                continue  # 跳过
            sim = cosine(hist, GALLERY_VECTORS[position][:HIST_BINS * 3])  # 直方图余弦相似度
            if sim > best:  # 更高
                best = sim  # 更新
        cosines[landmark["id"]] = round(best, 4)  # 记录
    ranked = []  # 排名结果
    for landmark in LANDMARKS:  # 遍历景点
        vote_share = votes.get(landmark["id"], 0.0) / total_votes  # 票数占比
        cos = cosines.get(landmark["id"], 0.0)  # 余弦相似度
        confidence = round(0.65 * vote_share + 0.35 * cos, 4)  # 融合置信度
        ranked.append({"landmark_id": landmark["id"], "name_en": landmark["name_en"],
                       "name_zh": landmark["name_zh"], "confidence": confidence,
                       "vote_share": round(vote_share, 4), "cosine": cos,
                       "palette": landmark["palette"]})  # 单项
    ranked.sort(key=lambda item: item["confidence"], reverse=True)  # 由高到低
    top = ranked[:3]  # 取前三
    # 第二条拒识规则：被判定的景点，其颜色签名必须与照片主色接近。
    # 只靠票数占比会把任何颜色硬塞进某一类；主色距离能识别出“这根本不是我们的景点”。
    # 注意：距离是对“被判定的那个景点”计算的，而不是对所有景点的最小值——
    # 否则只要五个景点里有一个颜色接近，就会放过一次错误的分类。
    gaps = {}  # 景点 -> 主色距离
    for landmark in LANDMARKS:  # 遍历景点
        best_gap = 999.0  # 该景点的最小距离
        for factor in (-0.28, -0.18, -0.06, 0.0, 0.12, 0.24):  # 遍历六档光照
            reference = _shade(landmark["palette"], factor)  # 该光照下的参考主色
            dist = math.sqrt(sum((dominant[i] - reference[i]) ** 2 for i in range(3)))  # RGB 欧氏距离
            if dist < best_gap:  # 更近
                best_gap = dist  # 更新
        gaps[landmark["id"]] = round(best_gap, 1)  # 记录
    candidate = top[0]["landmark_id"] if top else None  # 票数最高的景点
    palette_gap = gaps.get(candidate, 999.0)  # 它的主色距离
    predicted = None  # 预测景点
    if candidate and top[0]["confidence"] >= CONFIDENCE_FLOOR and palette_gap <= PALETTE_GAP_LIMIT:  # 两道门槛都通过
        predicted = next((item for item in LANDMARKS if item["id"] == candidate), None)  # 找到景点
    low = predicted is None  # 是否低置信
    if low and palette_gap > PALETTE_GAP_LIMIT:  # 被判定的景点颜色对不上
        explain_en = ("The best candidate is %s, but the photo's dominant colour %s is %.0f RGB units away "
                      "from its colour signature (limit %d). This photo probably does not show one of the five landmarks."
                      % (top[0]["name_en"] if top else "-", tuple(dominant), palette_gap, PALETTE_GAP_LIMIT))  # 英文
        explain_zh = ("最高票候选是%s，但照片主色 %s 与它的颜色签名相差 %.0f（阈值 %d），"
                      "这张照片很可能不是这五处景点之一。" % (top[0]["name_zh"] if top else "-", tuple(dominant),
                                                             palette_gap, PALETTE_GAP_LIMIT))  # 中文
    elif low:  # 颜色接近但置信度不足
        explain_en = ("Best match is only %.0f%% confident, below the %.0f%% acceptance floor. "
                      "Move closer, avoid backlight, and keep the landmark centred." % (
                          top[0]["confidence"] * 100, CONFIDENCE_FLOOR * 100)) if top else "No features received."  # 英文
        explain_zh = ("最高匹配只有 %.0f%% 置信度，低于 %.0f%% 的接受阈值。请靠近、避免逆光，并让建筑位于画面中央。"
                      % (top[0]["confidence"] * 100, CONFIDENCE_FLOOR * 100)) if top else "没有收到图像特征。"  # 中文
    else:  # 识别成功说明
        explain_en = ("%s matched with %.0f%% confidence. KNN voted %d of 3 nearest gallery templates for it; "
                      "colour-histogram cosine similarity is %.2f." % (predicted["name_en"], top[0]["confidence"] * 100,
                                                                       sum(1 for n in neighbors if
                                                                           n["label"] == predicted["id"]),
                                                                       top[0]["cosine"]))  # 英文
        explain_zh = ("判定为%s，置信度 %.0f%%。KNN 的 3 个最近邻中有 %d 个投给它，颜色直方图余弦相似度为 %.2f。"
                      % (predicted["name_zh"], top[0]["confidence"] * 100,
                         sum(1 for n in neighbors if n["label"] == predicted["id"]), top[0]["cosine"]))  # 中文
    return {  # 返回结果
        "predicted": predicted["id"] if predicted else None,  # 预测 id
        "predicted_en": predicted["name_en"] if predicted else "",  # 预测英文名
        "predicted_zh": predicted["name_zh"] if predicted else "",  # 预测中文名
        "top": top,  # 前三名
        "low_confidence": low,  # 是否低置信
        "confidence_floor": CONFIDENCE_FLOOR,  # 阈值
        "palette_gap": palette_gap,  # 主色与最近景点签名的距离
        "palette_gap_limit": PALETTE_GAP_LIMIT,  # 该距离的上限
        "features": {"histogram": hist, "brightness": round(brightness, 4), "edge_density": round(edge, 4),
                     "dominant": dominant, "vector_dim": len(vector)},  # 特征回显
        "conv": {"kernels": {k: v for k, v in TEXTURE_KERNELS.items()}, "maps": conv_maps,
                 "stats": conv_stats, "pooled_shape": [7, 7]},  # 卷积可视化
        "neighbors": neighbors,  # KNN 邻居
        "gallery_size": len(GALLERY_VECTORS),  # 模板总数
        "explain_en": explain_en, "explain_zh": explain_zh,  # 解释
        "latency_ms": int((time.time() - started) * 1000),  # 耗时
    }  # 返回结束


def _public_landmark(landmark, detail=False):  # 景点序列化
    """列表接口只给摘要；详情接口给故事、诗词、典故与讲解词。"""
    item = {"id": landmark["id"], "name_en": landmark["name_en"], "name_zh": landmark["name_zh"],
            "era_en": landmark["era_en"], "era_zh": landmark["era_zh"],
            "location_en": landmark["location_en"], "location_zh": landmark["location_zh"],
            "tags": landmark["tags"], "palette": landmark["palette"], "texture": landmark["texture"]}  # 公共字段
    if detail:  # 需要详情
        item.update({"story_en": landmark["story_en"], "story_zh": landmark["story_zh"],
                     "poem": landmark["poem"], "anecdotes": landmark["anecdotes"],
                     "narration_en": landmark["narration_en"], "narration_zh": landmark["narration_zh"]})  # 富文本
    else:  # 列表页
        item["story_en"] = landmark["story_en"][:150] + "…"  # 截断摘要
        item["story_zh"] = landmark["story_zh"][:80] + "…"  # 截断摘要
    return item  # 返回


# ---------------------------------------------------------------------------
# 五、路由
# ---------------------------------------------------------------------------

def _store():  # 共享数据仓库
    """Store 实例由 app.py 注入到 app.extensions。"""
    return current_app.extensions["store"]  # 返回实例


def _current_user():  # 解析当前用户
    """游客也可以用识别功能，但历史只对登录用户保存。"""
    header = request.headers.get("Authorization", "")  # 请求头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token",
                                                                                                "")  # Bearer 或 Cookie
    return _store().get_session_user(token) if token else None  # 查询会话


@bp.get("/engine/landmarks")  # 景点列表
def landmarks():  # 视图函数
    """返回五个景点的摘要信息（含调色板，前端据此生成示例图）。"""
    return jsonify({"ok": True, "data": {"landmarks": [_public_landmark(l) for l in LANDMARKS],
                                         "count": len(LANDMARKS), "feature_dim": FEATURE_DIM,
                                         "confidence_floor": CONFIDENCE_FLOOR}})  # 返回


@bp.get("/engine/landmarks/<landmark_id>")  # 景点详情
def landmark_detail(landmark_id):  # 视图函数
    """返回故事、诗词、典故与讲解词；非法 id 返回 404。"""
    found = next((l for l in LANDMARKS if l["id"] == landmark_id), None)  # 查找
    if found is None:  # 不存在
        return jsonify({"ok": False, "error": "landmark not found"}), 404  # 404
    return jsonify({"ok": True, "data": _public_landmark(found, detail=True)})  # 返回详情


@bp.post("/engine/recognize")  # 图像识别
def recognize_image():  # 视图函数
    """接收前端 canvas 提取的特征，返回景点 top3 与可解释证据。"""
    payload = request.get_json(silent=True) or {}  # 解析请求体
    if not payload.get("histogram"):  # 缺特征
        return jsonify({"ok": False, "error": "histogram is required"}), 400  # 返回 400
    try:  # 特征格式可能非法
        result = recognize(payload)  # 识别
    except (ValueError, TypeError) as exc:  # 校验失败
        return jsonify({"ok": False, "error": str(exc)}), 400  # 返回 400
    user = _current_user()  # 当前用户
    if user:  # 登录用户写历史
        _store().add_record(user["id"], "ar_recognition", {  # 保存记录
            "filename": (payload.get("filename") or "canvas capture")[:120],  # 文件名
            "predicted": result["predicted"], "predicted_en": result["predicted_en"],
            "predicted_zh": result["predicted_zh"],
            "confidence": result["top"][0]["confidence"] if result["top"] else 0,  # 置信度
            "low_confidence": result["low_confidence"],  # 是否低置信
            "top": result["top"],  # 前三名
            "summary_en": result["explain_en"], "summary_zh": result["explain_zh"],  # 摘要
            "dominant": result["features"]["dominant"],  # 主色
        })  # 记录结束
        _store().log(user["username"], "ar_recognize", {"predicted": result["predicted"],
                                                        "low": result["low_confidence"]})  # 审计
    return jsonify({"ok": True, "data": result})  # 返回结果


@bp.get("/engine/history")  # 识别历史
def history():  # 视图函数
    """返回当前用户最近的识别记录。"""
    user = _current_user()  # 当前用户
    if user is None:  # 游客
        return jsonify({"ok": True, "data": {"items": [], "guest": True}})  # 空列表
    rows = _store().list_records(user_id=user["id"], kind="ar_recognition", limit=30)  # 查询
    items = [{"id": r["id"], "at": r["created_at"], "payload": r["payload"]} for r in rows]  # 整理
    return jsonify({"ok": True, "data": {"items": items, "guest": False}})  # 返回


@bp.get("/engine/summary")  # 概览
def summary():  # 视图函数
    """给首页统计卡：景点数、模板数、特征维度、常见标签。"""
    tags = {}  # 标签计数
    for landmark in LANDMARKS:  # 遍历景点
        for tag in landmark["tags"]:  # 遍历标签
            tags[tag] = tags.get(tag, 0) + 1  # 累加
    return jsonify({"ok": True, "data": {"landmarks": len(LANDMARKS), "gallery": len(GALLERY_VECTORS),
                                         "feature_dim": FEATURE_DIM, "confidence_floor": CONFIDENCE_FLOOR,
                                         "tags": tags, "kernels": list(TEXTURE_KERNELS.keys())}})  # 返回
