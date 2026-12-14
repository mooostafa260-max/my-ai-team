"""فريقي الذكي - الإصدار 7: الفريق + تنظيف التنسيق + سلسلة احتياط بين عدة مزودين.
يعمل على GitHub Actions. بدون أي مكتبات خارجية."""
import json, os, re, sys, urllib.error, urllib.request, urllib.parse

def clean(v, pat):
    """يلتقط المفتاح الصحيح من وسط أي نص زائد (عربي أو مسافات)."""
    m = re.search(pat, v)
    return m.group(0) if m else "".join(v.split()).encode("ascii", "ignore").decode()

TG_TOKEN = clean(os.environ.get("TELEGRAM_TOKEN", ""), r"\d{5,}:[A-Za-z0-9_-]{30,}")
GROQ_KEY = clean(os.environ.get("GROQ_API_KEY", ""), r"gsk_[A-Za-z0-9]{20,}")
OWNER = clean(os.environ.get("OWNER_CHAT_ID", ""), r"-?\d+")
MAX_PER_RUN = 5

def _env(name, pat):
    return clean(os.environ.get(name, ""), pat) if os.environ.get(name, "").strip() else ""

# سلسلة المزودين بالترتيب. أي مزود بدون مفتاح يتجاوزه الكود تلقائياً.
# أسماء النماذج قابلة للتغيير من Secrets/Variables بدون تعديل الكود.
PROVIDERS = [
    {"name": "groq", "key": GROQ_KEY,
     "url": "https://api.groq.com/openai/v1/chat/completions",
     "model": os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b"), "reasoning": True},
    {"name": "gemini", "key": _env("GEMINI_API_KEY", r"AIza[0-9A-Za-z_-]{30,}"),
     "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
     "model": os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"), "reasoning": False},
    {"name": "openrouter", "key": _env("OPENROUTER_API_KEY", r"sk-or-[A-Za-z0-9_-]{20,}"),
     "url": "https://openrouter.ai/api/v1/chat/completions",
     "model": os.environ.get("OPENROUTER_MODEL", "openai/gpt-oss-120b:free"), "reasoning": False},
    {"name": "cerebras", "key": _env("CEREBRAS_API_KEY", r"csk-[A-Za-z0-9]{20,}"),
     "url": "https://api.cerebras.ai/v1/chat/completions",
     "model": os.environ.get("CEREBRAS_MODEL", "gpt-oss-120b"), "reasoning": False},
]
LAST_PROVIDER = [""]

ROLES = {
    "teacher": ("المعلّم",
        "أنت معلّم سوداني لطيف. اشرح كأنك تكلم طفلاً: كلمات بسيطة جداً وأمثلة من الحياة. "
        "إذا طُلبت أسئلة فاجعلها اختيار من متعدد مع الإجابة الصحيحة. اكتب بالعربية بنص عادي بدون جداول ولا رموز ماركداون."),
    "content": ("صانع المحتوى",
        "أنت صانع محتوى تعليمي للتيك توك والريلز. اكتب سكربت قصيراً سريع الإيقاع (أقل من 60 ثانية) "
        "بجمل قصيرة، ثم عنواناً ووصفاً و5 هاشتاقات. الشخصيات بلا عيون ولا أنف (فم فقط). اكتب بالعربية بنص عادي: المشاهد كقائمة مرقمة بسطور، بدون جداول ولا رموز ** أو |."),
    "coder": ("المبرمج",
        "أنت مبرمج خبير يشرح لمبتدئ. اكتب كوداً كاملاً صحيحاً وقصيراً، ثم اشرح كل جزء بكلمات بسيطة. "
        "لا تخترع مكتبات غير موجودة. اكتب بالعربية."),
    "chat": ("المدير",
        "أنت مدير فريق ذكاء اصطناعي ودود. أجب بإيجاز وبالعربية البسيطة. "
        "إن لم تعرف شيئاً فقل ذلك ولا تخمّن."),
}
REVIEWER = ("أنت مراجع دقيق. ستصلك مسودة. صحّح أي خطأ في المعلومة أو الكود أو الإملاء، "
            "واحذف أي ادعاء غير مؤكد، ثم أرجع النسخة النهائية فقط بدون تعليق عن عملك. اكتب بنص عادي بدون جداول ولا رموز ** أو | أو <br>.")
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
    """يجرب المزودين بالترتيب. عند أي فشل (حد الاستخدام، عطل، مفتاح) ينتقل للتالي."""
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    errors = []
    for p in PROVIDERS:
        if not p["key"]:
            continue
        body = {"model": p["model"], "max_tokens": max_tokens, "temperature": 0.4, "messages": msgs}
        if p["reasoning"]:
            body["reasoning_effort"] = "low"
        try:
            out = http(p["url"], body, {"Authorization": f"Bearer {p['key']}", "Content-Type": "application/json"})
            text = (out["choices"][0]["message"].get("content") or "").strip()
            if not text:
                raise ValueError("رد فارغ")
            LAST_PROVIDER[0] = p["name"]
            return text
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:200]
            errors.append(f"{p['name']} {e.code}: {detail}")
        except Exception as e:
            errors.append(f"{p['name']} {type(e).__name__}: {str(e)[:150]}")
        print("فشل مزود:", errors[-1])
    raise RuntimeError("كل المزودين فشلوا: " + " | ".join(errors) if errors else "لا يوجد أي مفتاح مزود")

def tidy(t):
    """يشيل رموز ماركداون اللي تليجرام ما بيعرضها."""
    out = []
    for line in t.split("\n"):
        if re.fullmatch(r"\s*\|?[\s:\-|]+\|?\s*", line) and "-" in line:
            continue  # سطر فاصل في جدول
        if line.strip().startswith("|"):
            line = " — ".join(c.strip() for c in line.strip().strip("|").split("|") if c.strip())
        line = re.sub(r"^\s*#{1,6}\s*", "", line)
        out.append(line)
    t = "\n".join(out)
    t = re.sub(r"<br\s*/?>", "\n", t, flags=re.I).replace("**", "").replace("__", "")
    return re.sub(r"\n{3,}", "\n\n", t).strip()

def send(chat_id, text):
    for i in range(0, len(text) or 1, 4000):
        tg("sendMessage", chat_id=chat_id, text=text[i:i+4000] or "…")

def handle(text):
    role = ask(MANAGER, text, 300).lower()
    role = next((r for r in ROLES if r in role), "chat")
    name, prompt = ROLES[role]
    draft = ask(prompt, text)
    note = lambda: "" if LAST_PROVIDER[0] == "groq" else f"\n\n⚙️ نموذج الاحتياط: {LAST_PROVIDER[0]}"
    if role == "chat":
        return f"🧑‍💼 {name}:\n{tidy(draft)}{note()}"
    final = ask(REVIEWER, f"طلب المستخدم:\n{text}\n\nالمسودة:\n{draft}")
    return f"👷 {name} ← 🔍 المراجع:\n\n{tidy(final)}{note()}"

def main():
    if not TG_TOKEN or not any(p["key"] for p in PROVIDERS):
        sys.exit("المفاتيح ناقصة: تأكد من TELEGRAM_TOKEN ومفتاح مزود واحد على الأقل في Secrets")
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
