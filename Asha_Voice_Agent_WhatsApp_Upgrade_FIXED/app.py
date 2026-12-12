import os, re, json, sqlite3, time, hmac, hashlib, base64
from pathlib import Path
from urllib.parse import urlencode
import httpx
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
app = FastAPI(title="Asha — AI Voice & WhatsApp Conversation Engine")
db = sqlite3.connect(BASE_DIR / "calls.db", check_same_thread=False)
db.row_factory = sqlite3.Row
db.executescript("""
CREATE TABLE IF NOT EXISTS customers(phone TEXT PRIMARY KEY, data TEXT);
CREATE TABLE IF NOT EXISTS calls(id INTEGER PRIMARY KEY, phone TEXT, direction TEXT, start REAL,
 duration REAL DEFAULT 0, status TEXT DEFAULT 'active', failure TEXT, transcript TEXT, data TEXT,
 result TEXT, summary TEXT);
""")
def ensure_column(table, name, declaration):
    cols = [r["name"] for r in db.execute(f"PRAGMA table_info({table})")]
    if name not in cols: db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {declaration}")
ensure_column("calls", "channel", "TEXT DEFAULT 'voice'")
ensure_column("customers", "last_call_id", "INTEGER")
db.commit()

FIELDS = ["name", "requirement", "budget", "interest", "callback_time"]
PROMPT = """You are Asha, a warm, natural customer conversation agent for Dream Homes, a real estate company in India.
Handle inbound and outbound conversations naturally, not as a rigid script. Speak in the customer's current language (English or Tamil); switch immediately when requested or clearly used by the customer.
Ask ONE short question at a time. Interpret answers in the context of the immediately preceding question. Acknowledge what the customer said.
Collect customer name, property requirement, budget in integer rupees, interest (low/medium/high), and preferred callback time.
If the customer changes a requirement, acknowledge the change and update it. If information conflicts with an earlier value, politely state both values and ask which is correct; do not overwrite until confirmed.
Answer unrelated questions briefly, then return to the next missing field without losing context. Never invent prices, property availability, offers, or commitments.
If interrupted, respond to the latest customer message. Keep replies concise and suitable for spoken or WhatsApp conversation.
Return only valid JSON: {"reply":str,"lang":"en-IN"|"ta-IN","updates":{field:value},"end":bool,"summary":str}"""

def llm(history, record, direction):
    required = ["LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"]
    if not all(os.getenv(k) for k in required): raise RuntimeError("LLM credentials are not configured")
    msgs = [{"role":"system","content":f"{PROMPT}\nChannel/direction: {direction}\nKnown customer record: {json.dumps(record,ensure_ascii=False)}"}]
    msgs += [{"role":"assistant" if role=="agent" else "user","content":txt} for role,txt in history[-16:]]
    response = httpx.post(os.environ["LLM_BASE_URL"].rstrip("/")+"/chat/completions", timeout=45,
        headers={"Authorization":"Bearer "+os.environ["LLM_API_KEY"]},
        json={"model":os.environ["LLM_MODEL"],"messages":msgs,"temperature":0.35})
    response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    match = re.search(r"\{.*\}", content, re.S)
    if not match: raise ValueError("LLM did not return JSON")
    out = json.loads(match.group(0))
    if not isinstance(out.get("updates",{}),dict) or not out.get("reply"): raise ValueError("Invalid agent response")
    return out

def rules_reply(text, record, last="", lang="en-IN"):
    t=text.lower().replace(",","").strip(" .!?")
    u={}
    if m:=re.search(r"(?:my name is|i am|i'm|this is) ([a-z]+(?: [a-z]+){0,2})",t): u["name"]=m[1].title()
    if m:=re.search(r"([\d.]+)\s*(lakh|lac|crore)",t): u["budget"]=int(float(m[1])*(1e7 if m[2]=="crore" else 1e5))
    if m:=re.search(r"\d+\s?bhk|villa|plot|apartment|flat|independent house",t): u["requirement"]=m[0]
    if "not interested" in t or (t=="no" and "interested" in last.lower()): u["interest"]="low"
    elif "interested" in t or "urgent" in t or t in ("yes","yeah","sure"): u["interest"]="high"
    if m:=re.search(r"(?:call(?: me)?(?: back)?|contact me)\s*(?:at|on)?\s*(tomorrow[\w ]*|\d+\s?[ap]m|monday|evening|morning)",t): u["callback_time"]=m[1]
    q=last.lower()
    if not u and t and not t.endswith("?"):
        if "name" in q:
            candidate=re.sub(r"^(?:i am|i'm|this is|it's|name is)\s+","",t)
            if re.fullmatch(r"[a-z]+(?: [a-z]+){0,2}",candidate) and candidate not in {"yes","no","ok","okay","hello","hi","bye"}: u["name"]=candidate.title()
        elif "budget" in q:
            if m:=re.search(r"\d+(?:\.\d+)?",t):
                value=float(m[0]);u["budget"]=int(value*1e5 if value<1000 else value)
        elif "interested" in q:
            if t in ("yes","yeah","sure","ok","okay"):u["interest"]="high"
            elif t in ("no","nope"):u["interest"]="low"
        elif "property" in q or "kind" in q:
            if t not in ("yes","no","ok","okay","hello","bye"):u["requirement"]=text.strip()
        elif "call you back" in q or "when should" in q:
            if t not in ("yes","no","ok","okay","hello","bye"):u["callback_time"]=text.strip()
    changed=[k for k in u if k in record and record[k]!=u[k]]
    if changed and not any(x in t for x in ("actually","correct","yes, change","that's right","that is right")):
        k=changed[0]
        return {"reply":f"I previously noted {record[k]} for {k}. You now mentioned {u[k]}. Which one should I keep?","updates":{},"end":False,"lang":"en-IN","summary":""}
    merged={**record,**u};missing=[f for f in FIELDS if not merged.get(f)]
    ask={"name":"May I know your name?","requirement":"What kind of property are you looking for?","budget":"What is your approximate budget?","interest":"Are you interested in buying soon?","callback_time":"When should our team call you back?"}
    if lang=="ta-IN":
        tamil={"name":"உங்கள் பெயரைத் தெரிந்துகொள்ளலாமா?","requirement":"எந்த வகையான property தேடுகிறீர்கள்?","budget":"உங்கள் approximate budget எவ்வளவு?","interest":"விரைவில் வாங்க ஆர்வமாக இருக்கிறதா?","callback_time":"எந்த நேரத்தில் எங்கள் team உங்களைத் தொடர்புகொள்ளலாம்?"}
        reply="நன்றி. Dream Homes team உங்களைத் தொடர்புகொள்வார்கள்." if not missing or u.get("interest")=="low" else ("சரி. "+tamil[missing[0]])
    else:
        reply="Thank you. Our Dream Homes team will contact you. Have a great day." if not missing or u.get("interest")=="low" else (("Thank you, "+u["name"]+". ") if "name" in u else ("Got it. " if u else "Sorry, I didn't catch that. "))+ask[missing[0]]
    return {"reply":reply,"updates":u,"end":not missing or u.get("interest")=="low","lang":lang,"summary":f"Lead details: {merged}"}

def generate(history, record, direction, lang="en-IN"):
    if all(os.getenv(k) for k in ("LLM_BASE_URL","LLM_API_KEY","LLM_MODEL")):
        try:return llm(history,record,direction)
        except Exception as e:
            app.state.last_llm_error=type(e).__name__
    return rules_reply(history[-1][1],record,history[-2][1] if len(history)>1 else "",lang)

def qualify(d):
    config=json.loads((BASE_DIR/"rules.json").read_text(encoding="utf-8"));p=config["points"];score=0
    try:
        if float(d.get("budget",0))>=config["min_budget"]:score+=p["budget"]
    except (TypeError,ValueError):pass
    if d.get("requirement"):score+=p["requirement"]
    score+=p.get("interest_"+str(d.get("interest","")).lower(),0)
    if d.get("callback_time"):score+=p["callback_time"]
    return f"{'Hot' if score>=config['hot'] else 'Warm' if score>=config['warm'] else 'Cold'} ({score})"

def record_of(phone):
    row=db.execute("SELECT data FROM customers WHERE phone=?",(phone,)).fetchone()
    return json.loads(row["data"]) if row else {}
def save_record(phone,data):
    db.execute("INSERT OR REPLACE INTO customers(phone,data) VALUES(?,?)",(phone,json.dumps(data,ensure_ascii=False)))
def normalize_phone(value): return re.sub(r"\D","",value or "")
def apply_updates(record,updates):
    for k,v in (updates or {}).items():
        if k in FIELDS and v not in (None,""):
            if k in record and record[k]!=v: record.setdefault("previous_values",{}).setdefault(k,[]).append(record[k])
            record[k]=v
    return record
def create_interaction(phone,direction,channel,history,record):
    cur=db.execute("INSERT INTO calls(phone,direction,start,status,transcript,data,result,channel) VALUES(?,?,?,?,?,?,?,?)",
        (phone,direction,time.time(),"active",json.dumps(history,ensure_ascii=False),json.dumps(record,ensure_ascii=False),qualify(record),channel))
    db.commit();return cur.lastrowid

@app.post("/api/start")
async def start(req:Request):
    body=await req.json();phone=normalize_phone(body.get("phone"))
    if len(phone)<6:return {"error":"Please enter a valid phone number."}
    direction=body.get("direction","inbound");data=record_of(phone);name=data.get("name","")
    hello=(f"Hello {name}, this is Asha from Dream Homes. " if name else "Hello, this is Asha from Dream Homes. ")
    hello+="I am calling about your property enquiry. Is this a good time?" if direction=="outbound" else "How can I help you today?"
    cid=create_interaction(phone,direction,"voice",[["agent",hello]],data)
    db.execute("UPDATE calls SET status='active' WHERE id=?",(cid,));db.commit()
    return {"id":cid,"reply":hello}

@app.post("/api/turn")
async def turn(req:Request):
    body=await req.json();cid=body["id"]
    row=db.execute("SELECT phone,direction,transcript FROM calls WHERE id=?",(cid,)).fetchone()
    if not row:return {"reply":"This conversation is no longer active.","end":True}
    phone=row["phone"];history=json.loads(row["transcript"] or "[]");txt=(body.get("text") or "").strip()
    if not txt:return {"reply":"Could you please repeat that?","end":False}
    history.append(["customer",txt]);record=record_of(phone)
    output=generate(history,record,row["direction"],body.get("lang","en-IN"))
    apply_updates(record,output.get("updates"));reply=output.get("reply") or "Could you tell me a little more?"
    history.append(["agent",reply]);save_record(phone,record)
    db.execute("UPDATE calls SET transcript=?,data=?,result=?,summary=?,failure=NULL WHERE id=?",
        (json.dumps(history,ensure_ascii=False),json.dumps(record,ensure_ascii=False),qualify(record),output.get("summary",""),cid));db.commit()
    return {**output,"reply":reply,"record":record,"result":qualify(record)}

@app.post("/api/end")
async def end(req:Request):
    b=await req.json()
    db.execute("UPDATE calls SET status=?,failure=coalesce(?,failure),duration=?-start WHERE id=?",
        (b["status"],b.get("failure"),time.time(),b["id"]));db.commit();return {"ok":True}

@app.post("/api/audio/{call_id}")
async def audio(call_id:int,req:Request):
    (BASE_DIR/"recordings").mkdir(exist_ok=True)
    with open(BASE_DIR/"recordings"/f"{call_id}.webm","wb") as f:f.write(await req.body())
    return {"ok":True}

@app.get("/api/calls")
def calls():
    cur=db.execute("SELECT * FROM calls ORDER BY id DESC");return [dict(r) for r in cur]

@app.get("/api/whatsapp/status")
def whatsapp_status():
    configured=all(os.getenv(k) for k in ("TWILIO_ACCOUNT_SID","TWILIO_AUTH_TOKEN","TWILIO_WHATSAPP_FROM"))
    return {"configured":configured,"provider":"Twilio WhatsApp","webhook":"/webhooks/whatsapp","public_base_url_configured":bool(os.getenv("PUBLIC_BASE_URL"))}

async def send_whatsapp(to,text):
    sid=os.getenv("TWILIO_ACCOUNT_SID");token=os.getenv("TWILIO_AUTH_TOKEN");sender=os.getenv("TWILIO_WHATSAPP_FROM")
    if not all((sid,token,sender)):raise HTTPException(503,"WhatsApp is not configured. Set Twilio credentials in environment variables.")
    to=to if to.startswith("whatsapp:") else "whatsapp:+"+normalize_phone(to)
    sender=sender if sender.startswith("whatsapp:") else "whatsapp:"+sender
    async with httpx.AsyncClient(timeout=25) as client:
        r=await client.post(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
            data={"From":sender,"To":to,"Body":text},auth=(sid,token))
    if r.status_code>=400:raise HTTPException(r.status_code,f"Twilio send failed: {r.text[:300]}")
    return r.json()

@app.post("/api/whatsapp/send")
async def whatsapp_send(req:Request):
    b=await req.json();phone=normalize_phone(b.get("phone"));message=(b.get("message") or "").strip()
    if len(phone)<8 or not message:raise HTTPException(400,"Provide a valid phone number and message.")
    result=await send_whatsapp(phone,message)
    record=record_of(phone);history=record.get("whatsapp_history",[]);history.append({"role":"agent","text":message,"at":time.time()})
    record["whatsapp_history"]=history[-30:];save_record(phone,record)
    cid=create_interaction(phone,"outbound WhatsApp","whatsapp",[["agent",message]],record)
    db.execute("UPDATE calls SET status='completed',duration=0,summary='Outbound WhatsApp message sent',result=? WHERE id=?",(qualify(record),cid));db.commit()
    return {"ok":True,"message_sid":result.get("sid"),"call_id":cid}

def validate_twilio(request_url,params,signature):
    token=os.getenv("TWILIO_AUTH_TOKEN")
    if not token:return False
    material=request_url+"".join(k+str(params[k]) for k in sorted(params))
    expected=base64.b64encode(hmac.new(token.encode(),material.encode(),hashlib.sha1).digest()).decode()
    return hmac.compare_digest(expected,signature or "")

@app.post("/webhooks/whatsapp")
async def whatsapp_webhook(req:Request):
    form=dict(await req.form());signature=req.headers.get("X-Twilio-Signature","")
    public=os.getenv("PUBLIC_BASE_URL","").rstrip("/")
    if os.getenv("TWILIO_VALIDATE_SIGNATURE","true").lower()=="true":
        url=public+"/webhooks/whatsapp" if public else str(req.url)
        if not validate_twilio(url,form,signature):raise HTTPException(403,"Invalid Twilio webhook signature.")
    from_number=normalize_phone(form.get("From","").replace("whatsapp:",""))
    incoming=(form.get("Body") or "").strip()
    if len(from_number)<8 or not incoming:return PlainTextResponse("OK")
    record=record_of(from_number);history=record.get("whatsapp_history",[])
    history.append({"role":"customer","text":incoming,"at":time.time()})
    prompt_history=[["customer" if x["role"]=="customer" else "agent",x["text"]] for x in history[-16:]]
    detected_lang="ta-IN" if re.search(r"[\\u0B80-\\u0BFF]",incoming) else "en-IN"
    output=generate(prompt_history,record,"inbound WhatsApp",detected_lang)
    apply_updates(record,output.get("updates"));reply=output.get("reply") or "Thanks for messaging Dream Homes. How can I help?"
    history.append({"role":"agent","text":reply,"at":time.time()});record["whatsapp_history"]=history[-30:];save_record(from_number,record)
    cid=create_interaction(from_number,"inbound WhatsApp","whatsapp",prompt_history+[["agent",reply]],record)
    db.execute("UPDATE calls SET status='completed',summary=?,result=? WHERE id=?",(output.get("summary","WhatsApp conversation turn"),qualify(record),cid));db.commit()
    try:await send_whatsapp(from_number,reply)
    except Exception as e:
        db.execute("UPDATE calls SET failure=? WHERE id=?",(f"WhatsApp reply failed: {type(e).__name__}",cid));db.commit()
        raise
    return PlainTextResponse("OK")

@app.get("/recordings/{call_id}")
def recording(call_id:int):return FileResponse(BASE_DIR/"recordings"/f"{call_id}.webm")
@app.get("/")
def home():return FileResponse(BASE_DIR/"index.html")
