# -*- coding: utf-8 -*-
"""domain/engine.py —— 智能文档问答系统（RAG）的业务核心。

本项目的 AI 定位：
1. 文本切块（chunking）：按句子边界把长文档切成 200~400 字、重叠 40 字的片段，
   这是检索增强生成（RAG）里最基础也最影响召回的一步；
2. BM25：词袋检索的经典排序函数，负责“字面命中”；
3. LSA（潜在语义分析）：对 TF-IDF 矩阵做截断 SVD，把词向量投影到低维语义空间，
   负责“换个说法也能找到”；
4. 混合检索：把 BM25 与 LSA 的分数归一化后加权融合，兼顾精确率与召回率；
5. 抽取式问答：不生成新句子，只从最相关的片段中挑出最相关的原句组成答案；
6. 置信度校准：融合分数、词覆盖率与头名间距共同决定置信度，低于阈值时明确拒答。

设计原则：
- 完全离线：文档、评测集、算法全部内置，不调用任何外部大模型；
- 每个回答都能追溯到 chunk 编号、章节与原文引用，杜绝“编造引用”；
- 双语：内置文档同时提供英文与中文正文，接口同时返回 *_en / *_zh 字段。
"""

# 标准库：正则、数学、时间、随机 id
import re  # 句子切分与提问清洗
import math  # 平方根与对数（BM25 / LSA 需要）
import secrets  # 生成自定义文档 id
from datetime import datetime  # 记录自定义文档创建时间

# Flask：蓝图、请求、JSON 响应、当前应用（取 Store）
from flask import Blueprint, request, jsonify, current_app

# 复用公共算法库：分词、句子切分、TF-IDF、BM25、余弦相似度
from core.ai_logic import tokenize, tfidf_fit, tfidf_vector, bm25_rank  # 分词 / TF-IDF / BM25

# 复用公共线性代数：对称矩阵特征分解（LSA 的核心）
from core.mini_ai import jacobi_eigen, dot

# 蓝图：create_app 会把它挂到 /api 下，因此路由实际是 /api/engine/...
bp = Blueprint("rag_qa_engine", __name__)

# 切块参数：目标 320 字、相邻块重叠 40 字（落在题目要求的 200~400 / 40 区间内）
CHUNK_SIZE = 320  # 单块最大字符数
CHUNK_OVERLAP = 40  # 相邻块重叠字符数
MAX_DOC_CHARS = 30000  # 自定义文档长度上限
MAX_CUSTOM_DOCS = 12  # 最多保存 12 篇自定义文档

# 置信度阈值：低于该值必须回答“文档中未找到依据”，宁可拒答也不编造
REFUSE_THRESHOLD = 0.22  # 融合分数阈值
LOW_COVERAGE = 0.30  # 查询词覆盖率下限

# ---------------------------------------------------------------------------
# 一、内置文档：《计算机网络协议手册》节选（中英双语，分节）
# 每节保留独立 id，切块时不会跨节，引用因此能精确到“章节 + 块号”。
# ---------------------------------------------------------------------------

SECTIONS = [  # 章节列表
    {
        "id": "overview",  # 章节 id
        "title_en": "1. The TCP/IP layered model",  # 英文标题
        "title_zh": "1. TCP/IP 分层模型",  # 中文标题
        "text_en": (  # 英文正文（多句，便于切块）
            "The TCP/IP suite organizes networking into four layers. The application layer contains protocols "
            "such as HTTP, DNS and TLS that talk directly to user software. The transport layer provides "
            "end-to-end delivery with TCP or UDP. The internet layer moves packets between networks using IP "
            "addressing and routing. The link layer frames bits on the local medium, for example Ethernet or "
            "Wi-Fi. Each layer adds its own header, and encapsulation means the payload of one layer becomes "
            "the payload of the next. A useful troubleshooting rule is to check layers from the bottom up: "
            "cable or Wi-Fi association first, then IP address and gateway, then transport ports, and finally "
            "application responses."
        ),
        "text_zh": (  # 中文正文
            "TCP/IP 协议族把网络分为四层。应用层包含 HTTP、DNS、TLS 等直接面向用户程序的协议；传输层用 "
            "TCP 或 UDP 提供端到端交付；网际层依靠 IP 地址与路由在不同网络之间转发分组；链路层负责在本地"
            "介质（以太网、Wi-Fi）上传输帧。每一层都会加上自己的首部，封装意味着上一层的载荷成为下一层的"
            "数据。排障时建议自下而上逐层检查：先看网线与 Wi-Fi 关联，再看 IP 地址和网关，然后确认端口，"
            "最后检查应用返回。"
        ),
    },
    {
        "id": "ip",  # IP 编址
        "title_en": "2. IPv4 addressing and subnetting",  # 标题
        "title_zh": "2. IPv4 编址与子网划分",  # 标题
        "text_en": (  # 英文
            "IPv4 addresses are 32 bits long and are written as four decimal octets. A host address is split "
            "into a network part and a host part by the subnet mask; CIDR notation writes the mask as a prefix "
            "length, so 192.168.10.0/24 contains 256 addresses, of which the first is the network address and "
            "the last is the broadcast address. Private ranges 10.0.0.0/8, 172.16.0.0/12 and 192.168.0.0/16 "
            "are not routed on the public internet. The default gateway is the router that a host sends "
            "packets to when the destination is outside its own subnet. ARP resolves an IPv4 address to a MAC "
            "address inside the local segment."
        ),
        "text_zh": (  # 中文
            "IPv4 地址是 32 位，通常写成四段十进制数。子网掩码把主机地址分成网络部分与主机部分；CIDR 用前缀"
            "长度表示掩码，例如 192.168.10.0/24 共有 256 个地址，第一个是网络地址，最后一个是广播地址。"
            "10.0.0.0/8、172.16.0.0/12、192.168.0.0/16 是私有地址段，不会在公网路由。默认网关是目的地址不在"
            "本子网时主机发送分组的出口路由器。ARP 负责在本地网段内把 IPv4 地址解析成 MAC 地址。"
        ),
    },
    {
        "id": "tcp",  # TCP
        "title_en": "3. TCP connection lifecycle",  # 标题
        "title_zh": "3. TCP 连接生命周期",  # 标题
        "text_en": (  # 英文
            "TCP provides a reliable, ordered byte stream. A connection begins with a three-way handshake: the "
            "client sends SYN with an initial sequence number, the server replies SYN-ACK, and the client "
            "completes with ACK. Teardown normally takes four steps because each direction is closed "
            "independently. Sequence numbers let the receiver detect loss and reorder segments, and "
            "acknowledgements plus retransmission timers recover missing data. Flow control uses the receive "
            "window so a fast sender cannot overwhelm a slow receiver. A TCP port identifies a process, and "
            "the socket pair of source address, source port, destination address and destination port "
            "identifies one connection."
        ),
        "text_zh": (  # 中文
            "TCP 提供可靠、有序的字节流。连接建立需要三次握手：客户端发送带初始序号的 SYN，服务器回复 "
            "SYN-ACK，客户端再回 ACK。断开通常需要四次挥手，因为两个方向要分别关闭。序号让接收方发现丢包并"
            "重排报文段，确认号加超时重传负责恢复丢失数据。流量控制使用接收窗口，避免发送方压垮接收方。端口"
            "标识进程，而源地址、源端口、目的地址、目的端口四元组标识一条连接。"
        ),
    },
    {
        "id": "congestion",  # 拥塞控制
        "title_en": "4. TCP congestion control",  # 标题
        "title_zh": "4. TCP 拥塞控制",  # 标题
        "text_en": (  # 英文
            "TCP congestion control adapts the sending rate to the network. Slow start begins with a small "
            "congestion window and doubles it every round trip until the slow-start threshold is reached. "
            "Congestion avoidance then increases the window by roughly one segment per round trip, which is "
            "additive increase. When a loss is detected, multiplicative decrease halves the window, giving the "
            "classic AIMD sawtooth. Fast retransmit reacts to three duplicate acknowledgements without waiting "
            "for a timeout, and fast recovery keeps the connection busy during the retransmission. Modern "
            "algorithms such as CUBIC and BBR change the growth function, but the goal remains the same: keep "
            "queues short while using the available bandwidth."
        ),
        "text_zh": (  # 中文
            "TCP 拥塞控制让发送速率适应网络。慢启动从较小的拥塞窗口开始，每经过一个往返就把窗口翻倍，直到"
            "到达慢启动阈值。之后进入拥塞避免，每个往返大约只增加一个报文段，这称为加法增大。检测到丢包时"
            "把窗口减半，即乘法减小，形成经典的 AIMD 锯齿。快速重传在收到三个重复确认时就重发，不必等待"
            "超时；快速恢复在重传期间继续发送数据。CUBIC、BBR 等新算法改变了增长函数，但目标不变：在利用"
            "带宽的同时保持队列较短。"
        ),
    },
    {
        "id": "http",  # HTTP
        "title_en": "5. HTTP versions and status codes",  # 标题
        "title_zh": "5. HTTP 版本与状态码",  # 标题
        "text_en": (  # 英文
            "HTTP is a request-response protocol. A request contains a method, a target path, headers and an "
            "optional body; a response contains a status code, headers and a body. GET should be safe and "
            "idempotent, PUT and DELETE are idempotent, and POST is neither. Common status codes are 200 for "
            "success, 301 and 302 for redirects, 304 for a cached copy, 400 for a malformed request, 401 and "
            "403 for authentication and authorization failures, 404 for a missing resource and 500 for a "
            "server error. HTTP/1.1 keeps connections alive but pipelines poorly; HTTP/2 multiplexes many "
            "streams over one TCP connection and compresses headers with HPACK, which removes head-of-line "
            "blocking at the HTTP layer."
        ),
        "text_zh": (  # 中文
            "HTTP 是请求—响应协议。请求包含方法、目标路径、首部和可选的主体；响应包含状态码、首部和主体。"
            "GET 应当安全且幂等，PUT 与 DELETE 幂等，POST 既不安全也不幂等。常见状态码有 200 成功、301/302 "
            "重定向、304 使用缓存、400 请求格式错误、401 未认证、403 无权限、404 资源不存在、500 服务器"
            "错误。HTTP/1.1 默认保持连接，但流水线效果有限；HTTP/2 在一条 TCP 连接上多路复用多个流，并用 "
            "HPACK 压缩首部，从而消除了 HTTP 层的队头阻塞。"
        ),
    },
    {
        "id": "dns",  # DNS
        "title_en": "6. DNS resolution and record types",  # 标题
        "title_zh": "6. DNS 解析与记录类型",  # 标题
        "text_en": (  # 英文
            "DNS maps names to records. A stub resolver first checks its own cache, then asks a recursive "
            "resolver. The recursive resolver walks the hierarchy: a root server points to the top-level "
            "domain, the TLD server points to the authoritative server, and the authoritative server returns "
            "the answer. Common record types are A for IPv4, AAAA for IPv6, CNAME for an alias, MX for mail "
            "routing, NS for delegation and TXT for verification text. TTL controls how long a record may be "
            "cached. DNS normally uses UDP port 53 and falls back to TCP for large answers or zone transfers; "
            "DNS over HTTPS and DNS over TLS encrypt the query on the wire."
        ),
        "text_zh": (  # 中文
            "DNS 把名字映射为记录。存根解析器先查本地缓存，再询问递归解析器。递归解析器沿层级查询：根服务器"
            "指向顶级域，顶级域服务器指向权威服务器，权威服务器返回最终答案。常见记录类型：A 对应 IPv4，"
            "AAAA 对应 IPv6，CNAME 表示别名，MX 负责邮件路由，NS 表示委派，TXT 常用于验证。TTL 决定记录"
            "可以缓存多久。DNS 通常使用 UDP 53 端口，应答较大或区域传送时回退到 TCP；DoH 与 DoT 则对查询"
            "做加密。"
        ),
    },
    {
        "id": "tls",  # TLS
        "title_en": "7. TLS handshake and certificates",  # 标题
        "title_zh": "7. TLS 握手与证书",  # 标题
        "text_en": (  # 英文
            "TLS protects application data with encryption, integrity checks and authentication. In TLS 1.2 a "
            "full handshake needs two round trips: the client sends a ClientHello with supported cipher "
            "suites, the server answers with a ServerHello and its certificate, the client verifies the "
            "certificate chain against trusted roots and checks the host name, then both sides derive session "
            "keys. TLS 1.3 reduces the full handshake to one round trip and supports 0-RTT resumption for "
            "repeat visitors, at the cost of replay risk. Certificates bind a public key to a domain and are "
            "signed by a certificate authority; expiry, wrong host name and incomplete chains are the most "
            "common handshake failures."
        ),
        "text_zh": (  # 中文
            "TLS 用加密、完整性校验和身份认证保护应用数据。TLS 1.2 的完整握手需要两个往返：客户端发送带密码"
            "套件的 ClientHello，服务器回复 ServerHello 与证书，客户端用受信任根证书验证证书链并检查域名，"
            "然后双方推导会话密钥。TLS 1.3 把完整握手压缩到一个往返，并支持对老用户 0-RTT 恢复，代价是重放"
            "风险。证书把公钥绑定到域名并由证书颁发机构签名；证书过期、域名不匹配、证书链不完整是最常见的"
            "握手失败原因。"
        ),
    },
    {
        "id": "udp",  # UDP / QUIC
        "title_en": "8. UDP, QUIC and HTTP/3",  # 标题
        "title_zh": "8. UDP、QUIC 与 HTTP/3",  # 标题
        "text_en": (  # 英文
            "UDP is a minimal datagram service: it adds ports and a checksum but no handshake, ordering or "
            "retransmission. That makes it suitable for DNS, real-time voice and video, online games and "
            "telemetry, where a late packet is worse than a lost one. Applications that need reliability must "
            "implement it themselves. QUIC builds streams, acknowledgements and encryption on top of UDP, "
            "moves congestion control into user space and avoids TCP head-of-line blocking, which is why "
            "HTTP/3 uses it. Because UDP has no connection state, NAT devices must keep a mapping alive with "
            "timers, and a long idle period can silently drop the path."
        ),
        "text_zh": (  # 中文
            "UDP 是最小的数据报服务：只提供端口和校验和，没有握手、排序与重传。因此它适合 DNS、实时语音视频、"
            "在线游戏和遥测等场景——在这些场景里，迟到的包比丢失的包更糟。需要可靠性的应用必须自己实现。"
            "QUIC 在 UDP 之上实现流、确认与加密，把拥塞控制移到用户态，并避免 TCP 的队头阻塞，HTTP/3 正是"
            "基于它。由于 UDP 没有连接状态，NAT 设备只能用定时器维持映射，长时间空闲会悄悄使路径失效。"
        ),
    },
    {
        "id": "nat",  # NAT
        "title_en": "9. NAT and port address translation",  # 标题
        "title_zh": "9. NAT 与端口地址转换",  # 标题
        "text_en": (  # 英文
            "NAT rewrites addresses at a router boundary. Basic NAT maps one private address to one public "
            "address, while port address translation multiplexes many private hosts behind a single public "
            "address by rewriting the source port. The translation table records the mapping so return "
            "traffic can be forwarded to the right internal host. NAT conserves IPv4 addresses but breaks "
            "end-to-end transparency: inbound connections need port forwarding, some peer-to-peer protocols "
            "need STUN or relay servers, and application payloads that embed IP addresses require an ALG. "
            "Hairpin NAT lets an internal client reach an internal server through its public address."
        ),
        "text_zh": (  # 中文
            "NAT 在路由器边界改写地址。基本 NAT 把一个私有地址映射为一个公网地址；端口地址转换则通过改写"
            "源端口，让多台内网主机共用一个公网地址。转换表记录映射关系，返回流量据此转发到正确的内网主机。"
            "NAT 节省了 IPv4 地址，却破坏了端到端透明性：外部主动连接需要端口映射，部分点对点协议需要 "
            "STUN 或中继，载荷中携带 IP 地址的协议需要 ALG。发夹 NAT 允许内网客户端通过公网地址访问同一"
            "内网的服务器。"
        ),
    },
    {
        "id": "ops",  # 排障
        "title_en": "10. A practical troubleshooting order",  # 标题
        "title_zh": "10. 实用的排障顺序",  # 标题
        "text_en": (  # 英文
            "A practical troubleshooting order starts with name resolution, because a wrong DNS answer makes "
            "every later step fail. Use ping to test reachability and latency, traceroute to see where the "
            "path stops, and curl with verbose output to inspect status codes and TLS errors. Check listening "
            "sockets and firewall rules before blaming the application. Packet capture on both ends "
            "distinguishes loss from delay and shows whether a handshake completes. Measure with timestamps "
            "so that retransmission and timeout behaviour can be explained rather than guessed."
        ),
        "text_zh": (  # 中文
            "实用的排障顺序从域名解析开始，因为错误的 DNS 答案会让后面每一步都失败。用 ping 测试可达性与"
            "时延，用 traceroute 观察路径在哪一跳中断，用 curl 的详细输出检查状态码与 TLS 错误。在怀疑应用"
            "之前先确认监听端口与防火墙规则。两端同时抓包可以区分丢包与时延，并看出握手是否完成。记录时间"
            "戳，才能解释重传与超时行为，而不是凭感觉猜测。"
        ),
    },
]  # 章节列表结束

# 内置文档的元信息（与 10 个章节一起构成默认知识库）
BUILTIN_DOC = {  # 字典
    "id": "networking",  # 文档 id
    "title_en": "Computer Networking Protocol Handbook (excerpt)",  # 英文标题
    "title_zh": "计算机网络协议手册（节选）",  # 中文标题
    "builtin": True,  # 内置标记
    "author_en": "Course reading pack",  # 英文来源
    "author_zh": "课程阅读材料",  # 中文来源
}  # 结束


# ---------------------------------------------------------------------------
# 二、切块：按句子边界累积到 200~400 字，相邻块重叠 40 字
# ---------------------------------------------------------------------------

def split_text_sentences(text):  # 技术文本专用句子切分
    """在句末标点处切分，但不切断 1.2 这类版本号与小数，避免把一句拆成碎片。"""
    protected = re.sub(r"(\d)\.(\d)", "\\1\u0001\\2", text or "")  # 用占位符保护小数点
    parts = re.split(r"(?<=[.!?。！？；;])(?:\s+|$)", protected)  # 只在标点后跟空白或结尾时切
    return [p.replace("\u0001", ".").strip() for p in parts if p and p.strip()]  # 还原小数点并去空


def _split_long_sentence(sentence, limit):  # 把超长句子硬切成若干片
    """单句超过 limit 时按字符窗口硬切，保证任何块都不会超过上限。"""
    pieces = []  # 结果容器
    start = 0  # 起始下标
    while start < len(sentence):  # 还有剩余字符
        pieces.append(sentence[start:start + limit])  # 截取一段
        start += limit  # 前进一个窗口
    return pieces  # 返回片段


def chunk_section(text, section_id, section_title_en, section_title_zh, lang, base_offset, chunk_index):  # 单节切块
    """把一节正文切成若干块，返回带全局字符偏移的块列表。

    切块策略（目的是让每块尽量落在 200~400 字，而不是留下几十字的尾巴）：
    1. 先按句子边界切分，超长句再硬切；
    2. 根据本节总长度决定块数 n，使平均长度落在 200~400 之间；
    3. 按等距边界分配句子，再给后续块加上不超过 40 字的重叠句；
    4. 用原始子串计算 start/end，来源查看器可以精确高亮。
    """
    sentences = []  # 句子容器
    for raw in split_text_sentences(text):  # 按句末标点切分（保护版本号）
        if len(raw) > CHUNK_SIZE:  # 单句过长
            sentences.extend(_split_long_sentence(raw, CHUNK_SIZE))  # 硬切成更小的片
        elif raw.strip():  # 正常句子
            sentences.append(raw.strip())  # 去掉首尾空白
    if not sentences:  # 本节没有内容
        return []  # 返回空列表
    pieces = []  # (句子, 节内起, 节内止)
    cursor = 0  # 搜索起点
    for sent in sentences:  # 定位每个句子
        idx = text.find(sent, cursor)  # 从上次结束位置向后找
        if idx < 0:  # 理论上不会发生（句子来自原文）
            idx = cursor  # 兜底
        pieces.append((sent, idx, idx + len(sent)))  # 记录节内偏移
        cursor = idx + len(sent)  # 前进
    total_chars = pieces[-1][2] - pieces[0][1]  # 本节正文长度
    n = max(1, int(math.ceil(total_chars / 360.0)))  # 先按 360 字估算块数
    if total_chars >= 200:  # 保证平均不低于 200 字
        n = min(n, max(1, total_chars // 200))  # 控制块数上限
    target = total_chars / float(n)  # 每块目标长度
    groups = []  # 句子分组
    current = []  # 当前组
    first_pos = pieces[0][1]  # 当前组起点
    k = 1  # 已到达的边界序号
    for idx, (sent, start, end) in enumerate(pieces):  # 逐句分配
        if not current:  # 新组
            first_pos = start  # 记录起点
        if current and (end - first_pos) > CHUNK_SIZE + 80:  # 再加这句会超过 400 字
            groups.append(current)  # 先结束当前组
            current = []  # 重置
            k = min(n, k + 1)  # 边界序号推进（不超过 n）
            first_pos = start  # 新组起点
        current.append((sent, start, end))  # 加入当前组
        boundary = pieces[0][1] + target * k  # 当前边界位置
        remaining = len(pieces) - idx - 1  # 后面还有多少句
        if end >= boundary and k < n and remaining >= (n - k):  # 到达边界且剩余句子够分
            groups.append(current)  # 结束当前组
            current = []  # 重置
            k += 1  # 下一个边界
    if current:  # 最后剩余
        groups.append(current)  # 作为最后一组
    chunks = []  # 块列表
    previous = None  # 上一块（用于重叠）
    for group in groups:  # 逐组生成块
        group_sentences = [item[0] for item in group]  # 句文本
        start = group[0][1]  # 块起点
        end = group[-1][2]  # 块终点
        if previous is not None:  # 不是第一块
            overlap = []  # 重叠句
            overlap_len = 0  # 重叠长度
            for sent, s_start, _s_end in reversed(previous):  # 从上一块尾部取
                if overlap_len + len(sent) > CHUNK_OVERLAP:  # 超过 40 字预算
                    break  # 停止
                overlap.insert(0, (sent, s_start, s_start + len(sent)))  # 插到最前保持顺序
                overlap_len += len(sent)  # 累加
            if overlap and (end - overlap[0][1]) <= CHUNK_SIZE + 80:  # 加上重叠后不超过 400 字
                group_sentences = [item[0] for item in overlap] + group_sentences  # 拼接句子
                start = overlap[0][1]  # 起点前移
        body = text[start:end]  # 精确原文字串
        chunks.append({  # 组装块
            "id": "c%02d" % (chunk_index[0] + 1),  # 全局块号
            "section": section_id,  # 章节 id
            "section_en": section_title_en,  # 英文章节名
            "section_zh": section_title_zh,  # 中文章节名
            "text": body,  # 块正文
            "start": base_offset + start,  # 全文起始偏移
            "end": base_offset + end,  # 全文结束偏移
            "sentences": group_sentences,  # 句子列表
        })  # 结束
        chunk_index[0] += 1  # 全局块号自增
        previous = group  # 更新上一块
    return chunks  # 返回块列表


def build_document_text(sections, lang):  # 把章节拼成整篇文档
    """返回 (全文, 章节元信息列表)，章节元信息含全文起止偏移，供来源高亮使用。"""
    parts = []  # 文本片段
    meta = []  # 章节元信息
    offset = 0  # 全局偏移
    for sec in sections:  # 遍历章节
        key = "text_" + lang  # 按语言选择正文
        title_key = "title_" + lang  # 按语言选择标题
        body = sec.get(key) or sec.get("text_en") or ""  # 兜底英文
        block = sec[title_key] + "\n" + body  # 标题 + 正文
        meta.append({  # 记录章节位置
            "id": sec["id"],  # 章节 id
            "title_en": sec["title_en"],  # 英文标题
            "title_zh": sec["title_zh"],  # 中文标题
            "start": offset,  # 章节起点
            "end": offset + len(block),  # 章节终点
            "chars": len(body),  # 正文字符数
        })  # 结束
        parts.append(block)  # 收集
        offset += len(block) + 2  # 加上分隔符长度
    return "\n\n".join(parts), meta  # 返回全文与元信息


def chunk_document(sections, lang):  # 整篇切块
    """逐节切块并维护全局块号；节的偏移用于来源高亮。"""
    _, meta = build_document_text(sections, lang)  # 先算章节偏移
    chunks = []  # 结果
    counter = [0]  # 用列表保存可变计数器
    for sec, info in zip(sections, meta):  # 逐节处理
        chunks.extend(chunk_section(  # 切块
            sec.get("text_" + lang) or sec.get("text_en") or "",  # 正文
            sec["id"],  # 章节 id
            sec["title_en"],  # 英文标题
            sec["title_zh"],  # 中文标题
            lang,  # 语言
            info["start"] + len(sec.get("title_" + lang, "")) + 1,  # 正文起点（跳过标题行）
            counter,  # 全局块号计数器
        ))  # 结束
    return chunks  # 返回块列表


# ---------------------------------------------------------------------------
# 三、LSA：对块向量做截断 SVD（在块-块 Gram 矩阵上做特征分解，规模小且稳定）
# ---------------------------------------------------------------------------

def lsa_fit(texts, k=4):  # 训练 LSA 模型
    """返回 {"model","comps","doc_coords","explained"}。

    model: TF-IDF 词表与 IDF；comps: 右奇异向量（词空间方向）；
    doc_coords: 每个块在 k 维语义空间的坐标；explained: 各主成分解释方差比例。
    """
    model = tfidf_fit(texts)  # 先得到 L2 归一化的 TF-IDF 向量
    vectors = model["vectors"]  # 块向量矩阵（n × d）
    n = len(vectors)  # 块数量
    if n == 0 or not vectors[0]:  # 空语料
        return {"model": model, "comps": [], "doc_coords": [], "explained": []}  # 返回空模型
    gram = [[0.0] * n for _ in range(n)]  # 块-块相似度矩阵
    for i in range(n):  # 双重循环
        for j in range(i, n):  # 只算上三角
            value = dot(vectors[i], vectors[j])  # 余弦相似度（向量已归一化）
            gram[i][j] = value  # 对称写入
            gram[j][i] = value  # 对称写入
    vals, vecs = jacobi_eigen(gram, iterations=60)  # 对称矩阵特征分解
    kk = max(1, min(k, n))  # 实际保留的语义维度
    total = sum(max(0.0, v) for v in vals) or 1.0  # 特征值总和（用于解释方差）
    comps = []  # 右奇异向量列表
    sigmas = []  # 奇异值列表
    for j in range(kk):  # 逐个主成分
        sigma = math.sqrt(max(0.0, vals[j]))  # 奇异值 = sqrt(特征值)
        sigmas.append(sigma)  # 记录
        if sigma <= 1e-9:  # 退化方向
            comps.append([0.0] * len(vectors[0]))  # 用零向量占位
            continue  # 继续下一个
        comp = [0.0] * len(vectors[0])  # 词空间方向容器
        for t in range(len(vectors[0])):  # 遍历词表维度
            comp[t] = sum(vecs[j][i] * vectors[i][t] for i in range(n)) / sigma  # v_j = X^T u_j / σ_j
        comps.append(comp)  # 收集
    doc_coords = [[vecs[j][i] * sigmas[j] for j in range(kk)] for i in range(n)]  # 块坐标 = u_j * σ_j
    explained = [max(0.0, vals[j]) / total for j in range(kk)]  # 解释方差比例
    return {"model": model, "comps": comps, "doc_coords": doc_coords, "explained": explained}  # 返回模型


def lsa_query(lsa, text):  # 把查询映射到语义空间
    """返回查询在 k 维空间中的坐标；坐标做 L2 归一化，便于直接算余弦。"""
    if not lsa["comps"]:  # 没有模型
        return []  # 返回空
    q = tfidf_vector(lsa["model"], text)  # TF-IDF 查询向量
    coords = [dot(q, comp) for comp in lsa["comps"]]  # 投影到各主成分
    norm = math.sqrt(sum(c * c for c in coords)) or 1.0  # 计算范数
    return [c / norm for c in coords]  # 归一化返回


def lsa_similarity(q_coords, doc_coords):  # 语义余弦相似度
    """查询坐标与块坐标的余弦相似度（两者都已归一化或长度可忽略）。"""
    if not q_coords or not doc_coords:  # 任一为空
        return 0.0  # 无相似度
    nq = math.sqrt(sum(c * c for c in q_coords)) or 1.0  # 查询范数
    nd = math.sqrt(sum(c * c for c in doc_coords)) or 1.0  # 块范数
    return dot(q_coords, doc_coords) / (nq * nd)  # 余弦


# ---------------------------------------------------------------------------
# 四、索引缓存：同一篇文档 + 同一语言只训练一次
# ---------------------------------------------------------------------------

_INDEX_CACHE = {}  # 键为 (doc_id, lang)


def get_sections(doc_id):  # 取文档章节
    """内置文档返回 SECTIONS；自定义文档把整篇正文当作一个章节。"""
    if doc_id == BUILTIN_DOC["id"]:  # 内置
        return SECTIONS  # 返回内置章节
    raw = _load_custom_docs()  # 读取自定义文档
    for item in raw:  # 遍历
        if item["id"] == doc_id:  # 命中
            return [{  # 包装成单章节
                "id": "custom",  # 章节 id
                "title_en": item["title"],  # 标题
                "title_zh": item["title"],  # 中文标题同标题
                "text_en": item["text"],  # 两种语言共用正文
                "text_zh": item["text"],  # 两种语言共用正文
            }]  # 结束
    return []  # 未找到


def get_index(doc_id, lang):  # 取（或训练）索引
    """返回 {"chunks","lsa","text","sections","doc"}；结果缓存，避免每次提问重训。"""
    key = (doc_id, lang)  # 缓存键
    if key in _INDEX_CACHE:  # 命中缓存
        return _INDEX_CACHE[key]  # 直接返回
    sections = get_sections(doc_id)  # 取章节
    if not sections:  # 文档不存在
        return None  # 返回 None
    text, section_meta = build_document_text(sections, lang)  # 全文与章节偏移
    chunks = chunk_document(sections, lang)  # 切块
    if not chunks:  # 没有可检索内容
        return None  # 返回 None
    lsa = lsa_fit([c["text"] for c in chunks], k=min(4, len(chunks)))  # 训练 LSA
    title = BUILTIN_DOC["title_" + lang] if doc_id == BUILTIN_DOC["id"] else sections[0]["title_" + lang]  # 标题
    bundle = {  # 组装索引
        "chunks": chunks,  # 块
        "lsa": lsa,  # LSA 模型
        "text": text,  # 全文
        "sections": section_meta,  # 章节偏移
        "doc": {"id": doc_id, "title": title, "builtin": doc_id == BUILTIN_DOC["id"]},  # 文档信息
    }  # 结束
    _INDEX_CACHE[key] = bundle  # 写入缓存
    return bundle  # 返回


# ---------------------------------------------------------------------------
# 五、混合检索：BM25 + LSA 归一化加权
# ---------------------------------------------------------------------------

def retrieve(query, bundle, weight_bm25=0.6, weight_lsa=0.4, top_k=None):  # 混合检索
    """返回按融合分数降序的块列表，每项含 bm25 / lsa / fused 三个分数。"""
    chunks = bundle["chunks"]  # 块
    texts = [c["text"] for c in chunks]  # 纯文本
    bm25_pairs = bm25_rank(query, texts)  # BM25 排序结果
    bm25_raw = [0.0] * len(chunks)  # 按块号存放原始分
    for idx, score in bm25_pairs:  # 遍历排序结果
        bm25_raw[idx] = score  # 写入
    bm25_max = max(bm25_raw) or 1.0  # 归一化分母
    lsa = bundle["lsa"]  # LSA 模型
    q_coords = lsa_query(lsa, query)  # 查询坐标
    lsa_raw = [lsa_similarity(q_coords, lsa["doc_coords"][i]) for i in range(len(chunks))]  # 语义相似度
    lsa_max = max(lsa_raw) or 1.0  # 归一化分母
    weights_sum = (weight_bm25 + weight_lsa) or 1.0  # 权重和，防止除零
    results = []  # 结果
    for i, chunk in enumerate(chunks):  # 逐块组装
        bm25_norm = bm25_raw[i] / bm25_max  # 归一化 BM25
        lsa_norm = lsa_raw[i] / lsa_max  # 归一化 LSA
        fused = (weight_bm25 * bm25_norm + weight_lsa * lsa_norm) / weights_sum  # 加权融合
        results.append({  # 单块结果
            "chunk": chunk,  # 块对象
            "bm25": round(bm25_raw[i], 4),  # 原始 BM25（调试页展示）
            "bm25_norm": round(bm25_norm, 4),  # 归一化 BM25
            "lsa": round(lsa_raw[i], 4),  # 原始语义相似度
            "lsa_norm": round(lsa_norm, 4),  # 归一化语义相似度
            "fused": round(fused, 4),  # 融合分数
        })  # 结束
    results.sort(key=lambda r: r["fused"], reverse=True)  # 降序
    if top_k:  # 需要截断
        results = results[:top_k]  # 取前 k
    return results  # 返回


def _query_coverage(query, text):  # 查询词覆盖率
    """查询词（去重）出现在文本中的比例，用于判断“是否真的问到了文档里的内容”。"""
    q_tokens = set(tokenize(query))  # 查询词集合
    if not q_tokens:  # 空查询
        return 0.0  # 覆盖率为 0
    d_tokens = set(tokenize(text))  # 文本词集合
    return len(q_tokens & d_tokens) / float(len(q_tokens))  # 交集比例


def _unknown_entities(question, doc_text):  # 检查问题中的专有实体是否在文档里
    """抽取大写缩写（BGP、OSPF、QUIC…），若文档完全没有该词则视为“无依据”。

    这是 RAG 的实体接地（entity grounding）检查：当用户问的协议/产品根本不在文档中时，
    即便个别通用词（如“路由器”）能匹配，也必须拒答。
    """
    doc_tokens = set(tokenize(doc_text))  # 文档词集合
    entities = re.findall(r"\b[A-Z][A-Z0-9\-]{1,6}\b", question or "")  # 大写缩写/型号
    unknown = []  # 未知实体
    for entity in entities:  # 逐个检查
        key = entity.lower().replace("-", "")  # 统一小写并去掉连字符
        if key not in doc_tokens and entity.lower() not in doc_tokens:  # 文档中不存在
            unknown.append(entity)  # 记录
    return unknown  # 返回未知实体列表


def _score_sentence(sentence, query, chunk_fused=0.0):  # 句子相关性打分
    """用词覆盖 + 句内 BM25 近似 + 所在块分数给句子打分，供抽取式问答使用。"""
    q_tokens = tokenize(query)  # 查询词
    s_tokens = set(tokenize(sentence))  # 句子词集合
    if not q_tokens or not s_tokens:  # 任一侧为空
        return 0.0  # 返回 0
    hits = sum(1 for t in q_tokens if t in s_tokens)  # 命中的查询词数量
    coverage = hits / float(len(q_tokens))  # 覆盖率
    density = hits / (len(s_tokens) ** 0.5)  # 命中密度（抑制长句）
    return round(0.55 * coverage + 0.25 * min(1.0, density) + 0.20 * chunk_fused, 4)  # 加权


def extract_answer(query, ranked, bundle, lang, max_sentences=3):  # 抽取式问答
    """从最相关的块中挑选句子组成答案，并返回引用信息。

    只允许同一章节的相邻块参与拼接，避免把“TLS 握手”的答案接到“排障步骤”的句子上。
    """
    citations = []  # 引用列表
    picks = []  # 选中的句子（保持原文顺序）
    top = ranked[0] if ranked else None  # 头名块
    if top is None:  # 没有候选
        return "", []  # 空答案
    top_section = top["chunk"]["section"]  # 头名章节
    floor = max(REFUSE_THRESHOLD, top["fused"] * 0.6)  # 允许参与拼接的最低分
    section_sentences = [s for c in bundle["chunks"] if c["section"] == top_section for s in c["sentences"]]  # 该章节的全部句子
    for item in ranked[:2]:  # 只看前两个块
        if item["fused"] < floor:  # 分数过低
            continue  # 跳过
        if item is not top and item["chunk"]["section"] != top_section:  # 不同章节
            continue  # 跳过，保证答案主题一致
        chunk = item["chunk"]  # 块
        scored = []  # 句子得分
        for sentence in chunk["sentences"]:  # 遍历块内句子
            scored.append((sentence, _score_sentence(sentence, query, item["fused"])))  # 打分
        scored.sort(key=lambda pair: pair[1], reverse=True)  # 降序
        best = scored[0] if scored else ("", 0.0)  # 最佳句
        if best[1] < 0.20:  # 句子与问题几乎无关
            continue  # 跳过该块
        if best[0] in picks:  # 避免重复句子
            continue  # 跳过
        picks.append(best[0])  # 记录最佳句
        sentence_index = section_sentences.index(best[0]) if best[0] in section_sentences else 0  # 在章节中的句子序号（用于跨语言镜像）
        citations.append({  # 记录引用
            "chunk_id": chunk["id"],  # 块编号
            "section": chunk["section"],  # 章节 id
            "section_en": chunk["section_en"],  # 英文章节名
            "section_zh": chunk["section_zh"],  # 中文章节名
            "quote": chunk["text"],  # 原文引用（整块）
            "highlight": best[0],  # 命中句（前端高亮）
            "start": chunk["start"],  # 全文起始偏移
            "end": chunk["end"],  # 全文结束偏移
            "bm25": item["bm25"],  # BM25 分数
            "lsa": item["lsa"],  # 语义分数
            "fused": item["fused"],  # 融合分数
            "sentence_score": best[1],  # 句子得分
            "sentence_index": sentence_index,  # 句序（跨语言对齐）
            "section_sentences": len(section_sentences),  # 该章节句子总数
        })  # 结束
        if len(picks) >= max_sentences:  # 已经够多
            break  # 停止
    answer = (" " if lang == "en" else "").join(picks[:max_sentences])  # 按语言拼接答案
    if len(answer) > 460:  # 控制答案长度
        answer = answer[:460].rstrip() + ("…" if lang == "zh" else " ...")  # 截断并加省略号
    return answer, citations  # 返回答案与引用


def calibrate_confidence(query, ranked, citations, found):  # 置信度校准
    """返回 (置信度 0~1, 各分项)；分项用于前端解释“为什么可信/不可信”。"""
    if not found or not ranked:  # 没有答案
        return 0.0, {"density": 0.0, "coverage": 0.0, "margin": 0.0, "support": 0.0}  # 全零
    top = ranked[0]  # 头名
    second = ranked[1] if len(ranked) > 1 else {"fused": 0.0}  # 次名
    density = min(1.0, top["fused"] / 0.75)  # 融合分数密度
    coverage = min(1.0, _query_coverage(query, top["chunk"]["text"]) / 0.6)  # 词覆盖率
    margin = (top["fused"] - second["fused"]) / max(1e-6, top["fused"])  # 头名领先程度
    support = min(1.0, len(citations) / 2.0)  # 引用支撑数量
    confidence = 0.42 * density + 0.28 * coverage + 0.18 * min(1.0, margin * 2.0) + 0.12 * support  # 加权
    return round(max(0.0, min(1.0, confidence)), 4), {  # 返回
        "density": round(density, 4),  # 密度分项
        "coverage": round(coverage, 4),  # 覆盖分项
        "margin": round(margin, 4),  # 间距分项
        "support": round(support, 4),  # 支撑分项
    }  # 结束


def answer_question(doc_id, lang, question, weight_bm25=0.6, weight_lsa=0.4):  # 单次问答主流程
    """返回结构化结果：答案、引用、置信度、检索前几名、是否拒答。"""
    bundle = get_index(doc_id, lang)  # 取索引
    if bundle is None:  # 文档不存在
        return None  # 交给路由报 404
    query = (question or "").strip()  # 清洗问题
    ranked = retrieve(query, bundle, weight_bm25, weight_lsa)  # 混合检索
    answer, citations = extract_answer(query, ranked, bundle, lang)  # 抽取答案
    top_fused = ranked[0]["fused"] if ranked else 0.0  # 头名融合分
    coverage = _query_coverage(query, ranked[0]["chunk"]["text"]) if ranked else 0.0  # 头名词覆盖
    unknown = _unknown_entities(query, bundle["text"])  # 未接地实体
    found = (bool(answer) and top_fused >= REFUSE_THRESHOLD  # 分数达标
             and coverage >= LOW_COVERAGE and not unknown)  # 覆盖达标且无未知实体
    confidence, parts = calibrate_confidence(query, ranked, citations, found)  # 置信度
    if not found:  # 拒答分支
        answer = REFUSAL_ZH if lang == "zh" else REFUSAL_EN  # 用对应语言的拒答文案
        citations = []  # 清空引用
        confidence = min(confidence, 0.18)  # 置信度压低
    return {  # 组装返回
        "doc": bundle["doc"],  # 文档信息
        "lang": lang,  # 语言
        "question": query,  # 问题
        "found": found,  # 是否找到依据
        "confidence": confidence,  # 置信度
        "confidence_parts": parts,  # 置信度分项
        "answer": answer,  # 当前语言答案
        "citations": citations,  # 当前语言引用
        "top_chunks": [  # 前 3 名（调试/可视化）
            {
                "chunk_id": item["chunk"]["id"],  # 块号
                "section": item["chunk"]["section"],  # 章节
                "fused": item["fused"],  # 融合分
                "bm25": item["bm25"],  # BM25
                "lsa": item["lsa"],  # LSA
                "preview": item["chunk"]["text"][:160],  # 摘要
            }
            for item in ranked[:3]  # 取前三
        ],
        "thresholds": {"fused": REFUSE_THRESHOLD, "coverage": LOW_COVERAGE},  # 阈值透出，便于解释
        "unknown_entities": unknown,  # 未在文档中出现的实体
        "query_terms": sorted(set(tokenize(query)))[:20],  # 查询词（调试）
    }  # 结束


def mirror_answer(primary, doc_id, target_lang):  # 跨语言镜像答案
    """把主语言的引用映射到另一种语言：按章节 + 句子相对位置对齐。

    为什么需要它：内置文档是中英对照的，用户可能用英文提问却希望同时看到中文答案。
    直接拿英文问题到中文索引里检索会失败，因此改为“先在一个语言里检索与抽取，
    再按章节与句子相对位置把命中的句子镜像到另一种语言”，这也是多语言 RAG 常见的引用对齐做法。
    """
    if not primary.get("found") or not primary.get("citations"):  # 没有答案
        return {"answer": REFUSAL_ZH if target_lang == "zh" else REFUSAL_EN, "citations": []}  # 返回拒答
    bundle = get_index(doc_id, target_lang)  # 目标语言索引
    mirrored = []  # 镜像引用
    picks = []  # 镜像答案句
    seen = set()  # 已使用的块，避免同一块重复出现
    for cit in primary["citations"]:  # 逐条引用
        section_chunks = [c for c in bundle["chunks"] if c["section"] == cit["section"]]  # 同章节块
        flat = [s for c in section_chunks for s in c["sentences"]]  # 同章节全部句子
        if not flat:  # 目标语言缺该章节
            continue  # 跳过
        total = max(1, cit.get("section_sentences", len(flat)))  # 主语言句子总数
        ratio = cit.get("sentence_index", 0) / float(max(1, total - 1))  # 相对位置 0~1
        idx = int(round(ratio * (len(flat) - 1)))  # 映射到目标语言句序
        sentence = flat[max(0, min(idx, len(flat) - 1))]  # 取出对应句
        chunk = next((c for c in section_chunks if sentence in c["sentences"]), section_chunks[0])  # 所在块
        picks.append(sentence)  # 收集答案句
        if chunk["id"] in seen:  # 同一块已经引用过
            continue  # 不再重复展示
        seen.add(chunk["id"])  # 标记已用
        mirrored.append({  # 组装镜像引用
            "chunk_id": chunk["id"],  # 目标语言块号
            "section": chunk["section"],  # 章节 id
            "section_en": chunk["section_en"],  # 英文名
            "section_zh": chunk["section_zh"],  # 中文名
            "quote": chunk["text"],  # 目标语言原文
            "highlight": sentence,  # 目标语言命中句
            "start": chunk["start"],  # 偏移
            "end": chunk["end"],  # 偏移
            "bm25": cit["bm25"],  # 分数沿用主语言（同一检索结果）
            "lsa": cit["lsa"],  # 分数沿用
            "fused": cit["fused"],  # 分数沿用
            "sentence_score": cit["sentence_score"],  # 句子分数沿用
            "sentence_index": idx,  # 目标语言句序
            "section_sentences": len(flat),  # 目标语言句子总数
        })  # 结束
    answer = (" " if target_lang == "en" else "").join(picks)  # 按语言拼接
    if len(answer) > 460:  # 控制长度
        answer = answer[:460].rstrip() + ("…" if target_lang == "zh" else " ...")  # 截断
    return {"answer": answer, "citations": mirrored}  # 返回


REFUSAL_EN = "Not found in the document. The selected document does not contain enough evidence to answer this question, so I will not guess."  # 英文拒答文案
REFUSAL_ZH = "文档中未找到依据。所选文档没有足够的证据回答这个问题，因此我不会编造答案。"  # 中文拒答文案

# ---------------------------------------------------------------------------
# 六、内置评测集：8 个可回答 + 2 个不可回答（用于计算命中率 / 引用覆盖率 / 拒答准确率）
# ---------------------------------------------------------------------------

EVAL_SET = [  # 评测题列表
    {
        "id": "e1",  # 题号
        "q_en": "How many round trips does a full TLS 1.3 handshake need?",  # 英文问题
        "q_zh": "TLS 1.3 的完整握手需要几个往返？",  # 中文问题
        "section": "tls",  # 期望章节
        "answerable": True,  # 可回答
    },
    {
        "id": "e2",
        "q_en": "What are the three messages of the TCP three-way handshake?",
        "q_zh": "TCP 三次握手包含哪三个报文？",
        "section": "tcp",
        "answerable": True,
    },
    {
        "id": "e3",
        "q_en": "Which IPv4 private ranges are not routed on the public internet?",
        "q_zh": "哪些 IPv4 私有地址段不会在公网路由？",
        "section": "ip",
        "answerable": True,
    },
    {
        "id": "e4",
        "q_en": "How does slow start increase the congestion window?",
        "q_zh": "慢启动如何增大拥塞窗口？",
        "section": "congestion",
        "answerable": True,
    },
    {
        "id": "e5",
        "q_en": "What is the difference between HTTP 401 and HTTP 403?",
        "q_zh": "HTTP 401 与 403 有什么区别？",
        "section": "http",
        "answerable": True,
    },
    {
        "id": "e6",
        "q_en": "Which DNS record type maps a name to an IPv6 address?",
        "q_zh": "哪种 DNS 记录类型把域名映射到 IPv6 地址？",
        "section": "dns",
        "answerable": True,
    },
    {
        "id": "e7",
        "q_en": "Why does HTTP/3 use QUIC on top of UDP?",
        "q_zh": "为什么 HTTP/3 在 UDP 之上使用 QUIC？",
        "section": "udp",
        "answerable": True,
    },
    {
        "id": "e8",
        "q_en": "What does port address translation rewrite?",
        "q_zh": "端口地址转换改写了什么？",
        "section": "nat",
        "answerable": True,
    },
    {
        "id": "e9",
        "q_en": "What is the maximum number of BGP peers a router can hold in this handbook?",
        "q_zh": "本手册中一台路由器最多可以维持多少个 BGP 邻居？",
        "section": "bgp",
        "answerable": False,  # 文档未涉及 BGP
    },
    {
        "id": "e10",
        "q_en": "What OSPF hello timer value does the handbook recommend?",
        "q_zh": "手册推荐的 OSPF Hello 定时器是多少秒？",
        "section": "ospf",
        "answerable": False,  # 文档未涉及 OSPF
    },
]  # 评测题结束


def _section_hit(ranked, expected, top_k=3):  # 判断期望章节是否进前 k
    """检索命中：前 k 个块里存在期望章节。"""
    for item in ranked[:top_k]:  # 只看前 k
        if item["chunk"]["section"] == expected:  # 章节匹配
            return True  # 命中
    return False  # 未命中


def run_eval(lang, doc_id=None):  # 运行内置评测
    """返回指标与逐题明细；所有计算离线完成。"""
    doc_id = doc_id or BUILTIN_DOC["id"]  # 默认评测内置文档
    bundle = get_index(doc_id, lang)  # 取索引
    if bundle is None:  # 文档不存在
        return None  # 交给路由报错
    rows = []  # 明细
    hit_count = 0  # 检索命中数
    cite_count = 0  # 引用覆盖数
    refusal_count = 0  # 正确拒答数
    answerable_count = 0  # 可回答题数
    unanswerable_count = 0  # 不可回答题数
    confidence_sum = 0.0  # 置信度总和
    for item in EVAL_SET:  # 逐题评测
        question = item["q_" + lang]  # 按语言取问题
        ranked = retrieve(question, bundle)  # 检索
        answer, citations = extract_answer(question, ranked, bundle, lang)  # 抽取
        top_fused = ranked[0]["fused"] if ranked else 0.0  # 头名分数
        coverage = _query_coverage(question, ranked[0]["chunk"]["text"]) if ranked else 0.0  # 覆盖率
        unknown = _unknown_entities(question, bundle["text"])  # 实体接地检查
        found = (bool(answer) and top_fused >= REFUSE_THRESHOLD  # 分数达标
                 and coverage >= LOW_COVERAGE and not unknown)  # 覆盖达标且无未知实体
        confidence, _ = calibrate_confidence(question, ranked, citations, found)  # 置信度
        if not found:  # 与线上回答保持一致
            citations = []  # 拒答时不保留引用
        hit = _section_hit(ranked, item["section"]) if item["answerable"] else None  # 检索命中
        cited = any(c["section"] == item["section"] for c in citations) if item["answerable"] else None  # 引用命中
        if item["answerable"]:  # 可回答题
            answerable_count += 1  # 计数
            hit_count += 1 if hit else 0  # 累加命中
            cite_count += 1 if cited else 0  # 累加引用覆盖
        else:  # 不可回答题
            unanswerable_count += 1  # 计数
            refusal_count += 1 if not found else 0  # 正确拒答
        confidence_sum += confidence  # 累加置信度
        rows.append({  # 明细行
            "id": item["id"],  # 题号
            "question": question,  # 问题
            "expected_section": item["section"],  # 期望章节
            "answerable": item["answerable"],  # 是否可回答
            "found": found,  # 是否给出答案
            "hit": hit,  # 检索命中
            "cited": cited,  # 引用覆盖
            "confidence": confidence,  # 置信度
            "top_chunk": ranked[0]["chunk"]["id"] if ranked else None,  # 头名块
            "top_section": ranked[0]["chunk"]["section"] if ranked else None,  # 头名章节
            "answer": answer,  # 答案
            "refusal": "" if found else (REFUSAL_ZH if lang == "zh" else REFUSAL_EN),  # 拒答文案
        })  # 结束
    metrics = {  # 汇总指标
        "hit_rate": round(hit_count / float(answerable_count), 3) if answerable_count else 0.0,  # 命中率
        "citation_coverage": round(cite_count / float(answerable_count), 3) if answerable_count else 0.0,  # 引用覆盖率
        "refusal_accuracy": round(refusal_count / float(unanswerable_count), 3) if unanswerable_count else 0.0,  # 拒答准确率
        "avg_confidence": round(confidence_sum / float(len(rows)), 3) if rows else 0.0,  # 平均置信度
        "answerable": answerable_count,  # 可回答题数
        "unanswerable": unanswerable_count,  # 不可回答题数
        "total": len(rows),  # 总题数
    }  # 结束
    return {"doc": bundle["doc"], "lang": lang, "metrics": metrics, "rows": rows}  # 返回


# ---------------------------------------------------------------------------
# 七、自定义文档：存 KV，供接口与索引共用
# ---------------------------------------------------------------------------

def _load_custom_docs():  # 读取自定义文档列表
    """从 KV 读取列表；任何异常都退化为空列表，保证主流程不崩。"""
    try:  # KV 读取可能失败
        data = _store().get_kv("rag:custom_docs", [])  # 键名固定
        return data if isinstance(data, list) else []  # 类型校验
    except Exception:  # 异常
        return []  # 返回空


def _save_custom_docs(docs):  # 保存自定义文档列表
    """只保留最近 MAX_CUSTOM_DOCS 篇，避免数据库无限增长。"""
    _store().set_kv("rag:custom_docs", docs[-MAX_CUSTOM_DOCS:])  # 截断后写入


def _doc_meta(item):  # 自定义文档的公开元信息
    """返回前端需要的字段，不暴露过长正文。"""
    return {  # 字典
        "id": item["id"],  # id
        "title_en": item["title"],  # 标题
        "title_zh": item["title"],  # 标题
        "builtin": False,  # 非内置
        "author_en": item.get("creator") or "user upload",  # 上传者
        "author_zh": item.get("creator") or "用户上传",  # 上传者
        "chars_en": len(item["text"]),  # 字符数
        "chars_zh": len(item["text"]),  # 字符数
        "creator": item.get("creator", ""),  # 创建者
        "created_at": item.get("created_at", ""),  # 创建时间
    }  # 结束


def list_documents():  # 文档清单
    """内置文档 + 自定义文档，附带两侧语言的块数量。"""
    docs = []  # 结果
    for lang in ("en", "zh"):  # 只用于计算块数
        bundle = get_index(BUILTIN_DOC["id"], lang)  # 取内置索引
        if bundle:  # 存在
            if lang == "en":  # 第一次循环时填充基本信息
                docs.append({  # 内置文档
                    "id": BUILTIN_DOC["id"],  # id
                    "title_en": BUILTIN_DOC["title_en"],  # 英文标题
                    "title_zh": BUILTIN_DOC["title_zh"],  # 中文标题
                    "builtin": True,  # 内置标记
                    "author_en": BUILTIN_DOC["author_en"],  # 来源
                    "author_zh": BUILTIN_DOC["author_zh"],  # 来源
                    "sections": len(SECTIONS),  # 章节数
                    "chunks_en": 0,  # 占位
                    "chunks_zh": 0,  # 占位
                    "chars_en": 0,  # 占位
                    "chars_zh": 0,  # 占位
                })  # 结束
            docs[0]["chunks_" + lang] = len(bundle["chunks"])  # 块数
            docs[0]["chars_" + lang] = len(bundle["text"])  # 字符数
    for item in _load_custom_docs():  # 自定义文档
        meta = _doc_meta(item)  # 元信息
        meta["sections"] = 1  # 单章节
        docs.append(meta)  # 加入
    return docs  # 返回


# ---------------------------------------------------------------------------
# 八、路由
# ---------------------------------------------------------------------------

def _store():  # 取共享数据仓库
    """从 Flask app 扩展中取出 Store 实例。"""
    return current_app.extensions["store"]  # 返回


def _current_user():  # 解析当前用户（允许游客）
    """与参考实现一致：优先 Bearer，其次 Cookie。"""
    header = request.headers.get("Authorization", "")  # 读取请求头
    token = header[7:].strip() if header.lower().startswith("bearer ") else request.cookies.get("token", "")  # 两种来源
    return _store().get_session_user(token) if token else None  # 查询会话


@bp.get("/engine/documents")  # 文档清单
def documents():  # 视图
    """返回内置与自定义文档，供前端下拉选择。"""
    return jsonify({"ok": True, "data": {"documents": list_documents(),
                                         "chunk": {"size": CHUNK_SIZE, "overlap": CHUNK_OVERLAP}}})  # 返回


@bp.post("/engine/document")  # 新增自定义文档
def add_document():  # 视图
    """校验标题与正文长度，切块预检后写入 KV。"""
    data = request.get_json(silent=True) or {}  # 解析请求体
    title = (data.get("title") or "").strip()  # 标题
    text = (data.get("text") or "").strip()  # 正文
    if not title or len(title) > 60:  # 标题校验
        return jsonify({"ok": False, "error": "title is required (max 60 chars)"}), 400  # 400
    if len(text) < 200:  # 正文太短
        return jsonify({"ok": False, "error": "document text must be at least 200 characters"}), 400  # 400
    if len(text) > MAX_DOC_CHARS:  # 正文太长
        return jsonify({"ok": False, "error": "document text is too large (max %d chars)" % MAX_DOC_CHARS}), 413  # 413
    docs = _load_custom_docs()  # 读取现有列表
    if len(docs) >= MAX_CUSTOM_DOCS:  # 数量上限
        return jsonify({"ok": False, "error": "document limit reached, delete the database to reset"}), 400  # 400
    user = _current_user()  # 当前用户
    item = {  # 新文档
        "id": "custom_" + secrets.token_hex(4),  # 随机 id
        "title": title,  # 标题
        "text": text,  # 正文
        "creator": user["username"] if user else "guest",  # 创建者
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),  # 时间
    }  # 结束
    docs.append(item)  # 追加
    _save_custom_docs(docs)  # 保存
    _INDEX_CACHE.pop((item["id"], "en"), None)  # 清理可能存在的旧缓存
    _INDEX_CACHE.pop((item["id"], "zh"), None)  # 清理可能存在的旧缓存
    if user:  # 登录用户写审计
        _store().log(user["username"], "rag_add_document", {"doc": item["id"], "chars": len(text)})  # 审计
    preview = get_index(item["id"], "en")  # 立刻建索引以验证可切块
    meta = _doc_meta(item)  # 元信息
    meta["sections"] = 1  # 单章节
    meta["chunks_en"] = len(preview["chunks"]) if preview else 0  # 英文块数
    meta["chunks_zh"] = len(preview["chunks"]) if preview else 0  # 中文块数（同一正文）
    return jsonify({"ok": True, "data": {"document": meta}})  # 返回


@bp.get("/engine/document")  # 文档详情（含全文与切块）
def document_detail():  # 视图
    """返回全文、章节偏移与所有块，供来源查看器高亮。"""
    doc_id = request.args.get("doc") or BUILTIN_DOC["id"]  # 文档 id
    lang = "zh" if request.args.get("lang") == "zh" else "en"  # 语言
    bundle = get_index(doc_id, lang)  # 取索引
    if bundle is None:  # 不存在
        return jsonify({"ok": False, "error": "document not found"}), 404  # 404
    return jsonify({"ok": True, "data": {  # 返回
        "doc": bundle["doc"],  # 文档
        "lang": lang,  # 语言
        "text": bundle["text"],  # 全文
        "sections": bundle["sections"],  # 章节偏移
        "chunks": bundle["chunks"],  # 块
        "lsa_explained": bundle["lsa"]["explained"],  # LSA 解释方差（可视化）
    }})  # 结束


@bp.post("/engine/ask")  # 问答主接口
def ask():  # 视图
    """混合检索 + 抽取式回答；同时给出英文与中文结果。"""
    data = request.get_json(silent=True) or {}  # 解析请求体
    question = (data.get("question") or "").strip()  # 问题
    if not question:  # 空问题
        return jsonify({"ok": False, "error": "question is required"}), 400  # 400
    if len(question) > 500:  # 问题过长
        return jsonify({"ok": False, "error": "question is too long (max 500 chars)"}), 413  # 413
    doc_id = data.get("doc") or BUILTIN_DOC["id"]  # 文档 id
    lang = "zh" if data.get("lang") == "zh" else "en"  # 语言
    try:  # 权重可能来自前端
        wb = float(data.get("weight_bm25", 0.6))  # BM25 权重
        wl = float(data.get("weight_lsa", 0.4))  # LSA 权重
    except (TypeError, ValueError):  # 非法数值
        wb, wl = 0.6, 0.4  # 回退默认
    wb = max(0.0, min(1.0, wb))  # 夹取
    wl = max(0.0, min(1.0, wl))  # 夹取
    if wb + wl <= 0:  # 权重全零
        wb, wl = 0.6, 0.4  # 回退默认
    primary = answer_question(doc_id, lang, question, wb, wl)  # 当前语言结果
    if primary is None:  # 文档不存在
        return jsonify({"ok": False, "error": "document not found"}), 404  # 404
    other_lang = "zh" if lang == "en" else "en"  # 另一种语言
    other = mirror_answer(primary, doc_id, other_lang)  # 按章节/句序镜像，避免跨语言检索失败
    found = primary["found"]  # 以当前语言为准
    answer_en = primary["answer"] if lang == "en" else other["answer"]  # 英文答案
    answer_zh = primary["answer"] if lang == "zh" else other["answer"]  # 中文答案
    citations_en = primary["citations"] if lang == "en" else other["citations"]  # 英文引用
    citations_zh = primary["citations"] if lang == "zh" else other["citations"]  # 中文引用
    result = {  # 合并返回
        "doc": primary["doc"],  # 文档
        "lang": lang,  # 语言
        "question": question,  # 问题
        "found": found,  # 是否找到
        "confidence": primary["confidence"],  # 置信度
        "confidence_parts": primary["confidence_parts"],  # 分项
        "answer_en": answer_en,  # 英文答案
        "answer_zh": answer_zh,  # 中文答案
        "citations": primary["citations"],  # 当前语言引用
        "citations_en": citations_en,  # 英文引用
        "citations_zh": citations_zh,  # 中文引用
        "top_chunks": primary["top_chunks"],  # 前三个块
        "thresholds": primary["thresholds"],  # 阈值
        "query_terms": primary["query_terms"],  # 查询词
        "weights": {"bm25": wb, "lsa": wl},  # 实际权重
    }  # 结束
    user = _current_user()  # 当前用户
    if user:  # 登录用户保存历史
        _store().add_record(user["id"], "rag_ask", {  # 写记录
            "question": question,  # 问题
            "doc": doc_id,  # 文档
            "lang": lang,  # 语言
            "found": found,  # 是否找到
            "confidence": primary["confidence"],  # 置信度
            "answer_en": answer_en[:800],  # 英文答案（截断）
            "answer_zh": answer_zh[:800],  # 中文答案（截断）
            "sections": [c["section"] for c in primary["citations"]],  # 引用章节
        })  # 结束
        _store().log(user["username"], "rag_ask",
                     {"doc": doc_id, "found": found, "confidence": primary["confidence"]})  # 审计
    return jsonify({"ok": True, "data": result})  # 返回


@bp.get("/engine/debug")  # 检索调试
def debug():  # 视图
    """返回每个块的 BM25 / LSA / 融合分数与排名，便于解释“为什么选中它”。"""
    query = (request.args.get("q") or "").strip()  # 查询
    doc_id = request.args.get("doc") or BUILTIN_DOC["id"]  # 文档
    lang = "zh" if request.args.get("lang") == "zh" else "en"  # 语言
    bundle = get_index(doc_id, lang)  # 索引
    if bundle is None:  # 不存在
        return jsonify({"ok": False, "error": "document not found"}), 404  # 404
    if not query:  # 空查询
        return jsonify({"ok": False, "error": "query parameter q is required"}), 400  # 400
    ranked = retrieve(query, bundle)  # 检索
    rank_map = {item["chunk"]["id"]: i + 1 for i, item in enumerate(ranked)}  # 块号 -> 排名
    rows = []  # 表格行
    for item in ranked:  # 遍历（已按融合分排序）
        rows.append({  # 单行
            "rank": rank_map[item["chunk"]["id"]],  # 排名
            "chunk_id": item["chunk"]["id"],  # 块号
            "section": item["chunk"]["section"],  # 章节
            "section_en": item["chunk"]["section_en"],  # 英文名
            "section_zh": item["chunk"]["section_zh"],  # 中文名
            "chars": len(item["chunk"]["text"]),  # 字符数
            "bm25": item["bm25"],  # 原始 BM25
            "bm25_norm": item["bm25_norm"],  # 归一化 BM25
            "lsa": item["lsa"],  # 原始语义分
            "lsa_norm": item["lsa_norm"],  # 归一化语义分
            "fused": item["fused"],  # 融合分
            "preview": item["chunk"]["text"][:220],  # 预览
        })  # 结束
    max_fused = rows[0]["fused"] if rows else 0.0  # 最高分（画柱状图用）
    return jsonify({"ok": True, "data": {  # 返回
        "query": query,  # 查询
        "lang": lang,  # 语言
        "doc": bundle["doc"],  # 文档
        "weights": {"bm25": 0.6, "lsa": 0.4},  # 默认权重（前端可改后重查）
        "query_terms": sorted(set(tokenize(query)))[:30],  # 查询词
        "rows": rows,  # 全部块
        "max_fused": max_fused,  # 最高融合分
        "lsa_explained": bundle["lsa"]["explained"],  # LSA 解释方差
        "chunk_config": {"size": CHUNK_SIZE, "overlap": CHUNK_OVERLAP},  # 切块配置
    }})  # 结束


@bp.get("/engine/eval")  # 内置评测
def evaluate():  # 视图
    """运行 10 条内置问答，返回命中率 / 引用覆盖率 / 拒答准确率。"""
    lang = request.args.get("lang") or "both"  # en / zh / both
    doc_id = request.args.get("doc") or BUILTIN_DOC["id"]  # 文档
    payload = {"doc_id": doc_id, "questions": len(EVAL_SET)}  # 基础信息
    if lang in ("en", "zh"):  # 单一语言
        result = run_eval(lang, doc_id)  # 运行
        if result is None:  # 文档不存在
            return jsonify({"ok": False, "error": "document not found"}), 404  # 404
        payload["results"] = [result]  # 单项
    else:  # 双语
        results = []  # 结果列表
        for code in ("en", "zh"):  # 两种语言
            result = run_eval(code, doc_id)  # 运行
            if result:  # 有效
                results.append(result)  # 收集
        payload["results"] = results  # 写入
    return jsonify({"ok": True, "data": payload})  # 返回


@bp.get("/engine/history")  # 问答历史
def history():  # 视图
    """返回当前用户的问答记录（未登录返回空列表，前端仍可体验）。"""
    user = _current_user()  # 当前用户
    if not user:  # 游客
        return jsonify({"ok": True, "data": {"history": [], "guest": True}})  # 空历史
    records = _store().list_records(user_id=user["id"], kind="rag_ask", limit=40)  # 读取记录
    items = []  # 结果
    for rec in records:  # 逐条转换
        p = rec["payload"]  # 载荷
        items.append({  # 单条
            "id": rec["id"],  # 记录 id
            "question": p.get("question", ""),  # 问题
            "doc": p.get("doc", ""),  # 文档
            "lang": p.get("lang", "en"),  # 语言
            "found": p.get("found", False),  # 是否找到
            "confidence": p.get("confidence", 0),  # 置信度
            "answer_en": p.get("answer_en", ""),  # 英文答案
            "answer_zh": p.get("answer_zh", ""),  # 中文答案
            "sections": p.get("sections", []),  # 引用章节
            "created_at": rec["created_at"],  # 时间
        })  # 结束
    return jsonify({"ok": True, "data": {"history": items, "guest": False}})  # 返回
