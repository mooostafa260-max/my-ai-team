"""فريقي الذكي - الجزء 3: المدير + المعلم + صانع المحتوى + المبرمج + المراجع.
يعمل على GitHub Actions. بدون أي مكتبات خارجية."""
import json, os, re, sys, urllib.error, urllib.request, urllib.parse

def clean(v, pat):
    """يلتقط المفتاح الصحيح من وسط أي نص زائد (عربي أو مسافات)."""
    m = re.search(pat, v)
    return m.group(0) if m else "".join(v.split()).encode("ascii", "ignore").decode()

TG_TOKEN = clean(os.environ.get("TELEGRAM_TOKEN", ""), r"\d{5,}:[A-Za-z0-9_-]{30,}")
GROQ_KEY = clean(os.environ.get("GROQ_API_KEY", ""), r"gsk_[A-Za-z0-9]{20,}")
OWNER = clean(os.environ.get("OWNER_CHAT_ID", ""), r"-?\d+")
MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
MAX_PER_RUN = 5

ROLES = {
    "teacher": ("المعلّم",
        "أنت معلّم سوداني لطيف. اشرح كأنك تكلم طفلاً: كلمات بسيطة جداً وأمثلة من الحياة. "
        "إذا طُلبت أسئلة فاجعلها اختيار من متعدد مع الإجابة الصحيحة. اكتب بالعربية."),
    "content": ("صانع المحتوى",
        "أنت صانع محتوى تعليمي للتيك توك والريلز. اكتب سكربت قصيراً سريع الإيقاع (أقل من 60 ثانية) "
        "بجمل قصيرة، ثم عنواناً ووصفاً و5 هاشتاقات. الشخصيات بلا عيون ولا أنف (فم فقط). اكتب بالعربية."),
    "coder": ("المبرمج",
        "أنت مبرمج خبير يشرح لمبتدئ. اكتب كوداً كاملاً صحيحاً وقصيراً، ثم اشرح كل جزء بكلمات بسيطة. "
        "لا تخترع مكتبات غير موجودة. اكتب بالعربية."),
    "chat": ("المدير",
        "أنت مدير فريق ذكاء اصطناعي ودود. أجب بإيجاز وبالعربية البسيطة. "
        "إن لم تعرف شيئاً فقل ذلك ولا تخمّن."),
}
REVIEWER = ("أنت مراجع دقيق. ستصلك مسودة. صحّح أي خطأ في المعلومة أو الكود أو الإملاء، "
            "واحذف أي ادعاء غير مؤكد، ثم أرجع النسخة النهائية فقط بدون تعليق عن عملك.")
MANAGER = ("صنّف رسالة المستخدم بكلمة واحدة فقط من هذه: teacher (شرح درس أو أسئلة)، "
           "content (سكربت أو منشور أو فيديو)، coder (كود أو برمجة)، chat (غير ذلك). "
           "أجب بالكلمة فقط.")

def http(url, data=None, headers=None):
    body = json.dumps(data).encode() if isinstance(data, dict) else data
    hdrs = {"User-Agent": "Mozilla/5.0 (compatible; my-ai-team/1.0)", "Accept": "application/json"}
    hdrs.update(headers or {})
    req = urllib.request.Request(url, data=body, headers=hdrs)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())

def tg(method, **params):
    url = f"https://api.telegram.org/bot{TG_TOKEN}/{method}"
    return http(url, urllib.parse.urlencode(params).encode())

def ask(system, user, max_tokens=1500):
    body = {"model": MODEL, "max_tokens": max_tokens, "temperature": 0.4,
            "reasoning_effort": "low",
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    try:
        out = http("https://api.groq.com/openai/v1/chat/completions", body,
                   {"Authorization": f"Bearer {GROQ_KEY}", "Content-Type": "application/json"})
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:400]
        print("GROQ ERROR", e.code, detail)
        raise RuntimeError(f"Groq {e.code}: {detail}") from e
    return (out["choices"][0]["message"].get("content") or "").strip()

def send(chat_id, text):
    for i in range(0, len(text) or 1, 4000):
        tg("sendMessage", chat_id=chat_id, text=text[i:i+4000] or "…")

def handle(text):
    role = ask(MANAGER, text, 300).lower()
    role = next((r for r in ROLES if r in role), "chat")
    name, prompt = ROLES[role]
    draft = ask(prompt, text)
    if role == "chat":
        return f"🧑‍💼 {name}:\n{draft}"
    final = ask(REVIEWER, f"طلب المستخدم:\n{text}\n\nالمسودة:\n{draft}")
    return f"👷 {name} ← 🔍 المراجع:\n\n{final}"

def main():
    if not TG_TOKEN or not GROQ_KEY:
        sys.exit("المفاتيح ناقصة: تأكد من TELEGRAM_TOKEN و GROQ_API_KEY في Secrets")
    ups = tg("getUpdates", timeout=0)["result"]
    if not ups:
        print("لا رسائل جديدة"); return
    tg("getUpdates", offset=ups[-1]["update_id"] + 1, timeout=0)  # تأكيد الاستلام
    done = 0
    for u in ups:
        m = u.get("message") or {}
        chat_id = str(m.get("chat", {}).get("id", ""))
        text = m.get("text")
        if not chat_id or not text:
            continue
        if not OWNER:
            send(chat_id, f"رقم محادثتك هو: {chat_id}\nضعه في Secret باسم OWNER_CHAT_ID ثم أرسل رسالتك مرة تانية.")
            continue
        if chat_id != OWNER:
            continue  # يتجاهل أي شخص غيرك
        if text.startswith("/start"):
            send(chat_id, "أهلاً! أنا فريقك الذكي 👋 أرسل طلبك: شرح درس، سكربت، أو كود."); continue
        if done >= MAX_PER_RUN:
            send(chat_id, "عندي طلبات كتيرة، أرسل الباقي بعد شوية."); break
        try:
            send(chat_id, handle(text))
        except Exception as e:
            print("خطأ:", type(e).__name__, e)
            send(chat_id, f"حصل خطأ 😕\nالسبب: {type(e).__name__}: {str(e)[:500]}")
        done += 1

if __name__ == "__main__":
    main()
