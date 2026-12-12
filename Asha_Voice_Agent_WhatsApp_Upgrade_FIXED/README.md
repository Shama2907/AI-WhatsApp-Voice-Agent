# Asha — Dream Homes Voice & WhatsApp Conversation Engine

This upgrade preserves the original Asha Voice Studio interface and adds backend WhatsApp automation. The existing visual design, voice orb, live transcript, lead intelligence panel, and call dashboard are unchanged.

## Run locally (voice demo)

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 in Chrome. Allow microphone access. Browser speech recognition and speech synthesis provide the local voice demo. Use the text reply box if microphone speech recognition is unavailable.

## Enable natural AI conversations

Copy `.env.example` to `.env` and set your LLM provider values. Export those values into the terminal environment before starting Uvicorn (the app does not automatically load `.env`).

PowerShell example:
```powershell
$env:LLM_BASE_URL="https://your-provider/v1"
$env:LLM_API_KEY="your-key"
$env:LLM_MODEL="your-model"
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Without LLM credentials the app uses a lightweight rule-based demo fallback. The fallback is intentionally limited; use an LLM for robust natural Tamil/English conversation, nuanced contradiction clarification, and unrelated-question handling.

## Enable real WhatsApp messaging (Twilio)

1. Create/configure a Twilio account and enable its WhatsApp Sandbox or an approved WhatsApp sender.
2. Expose your local server through an HTTPS tunnel (for example, ngrok): `ngrok http 8000`.
3. Set the environment variables from `.env.example`:
   - `TWILIO_ACCOUNT_SID`
   - `TWILIO_AUTH_TOKEN`
   - `TWILIO_WHATSAPP_FROM` (for the sandbox, usually `whatsapp:+14155238886`)
   - `PUBLIC_BASE_URL` (the HTTPS tunnel URL, without a trailing slash)
4. In Twilio WhatsApp Sandbox settings, set **WHEN A MESSAGE COMES IN** to:
   `https://YOUR-PUBLIC-HTTPS-URL/webhooks/whatsapp`
   Use HTTP POST.
5. Join the Sandbox from the customer WhatsApp account using the join code shown by Twilio.
6. Start the app and send a WhatsApp message to the Sandbox number. Asha will respond using the LLM (or demo fallback).

Twilio signature validation is enabled by default. `PUBLIC_BASE_URL` must exactly match the public HTTPS URL configured in Twilio. For local-only webhook testing you can temporarily set `TWILIO_VALIDATE_SIGNATURE=false`; do not disable validation in a deployed environment.

WhatsApp business-initiated messages outside the customer-service window may require an approved WhatsApp template. Twilio/Meta messaging policies, opt-in requirements, sandbox restrictions, and charges apply. Obtain customer consent before sending messages or recording audio.

## Backend API

- `POST /api/start` — start a simulated browser voice conversation.
- `POST /api/turn` — submit a recognized/typed customer turn; returns contextual AI reply and updated lead record.
- `POST /api/end` — close a voice conversation and record outcome.
- `POST /api/audio/{call_id}` — store permitted browser audio sample.
- `GET /api/calls` — call and WhatsApp interaction history for the dashboard.
- `GET /api/whatsapp/status` — WhatsApp configuration status.
- `POST /api/whatsapp/send` — send an outbound WhatsApp message. JSON: `{"phone":"919000000001","message":"Hello from Dream Homes"}`.
- `POST /webhooks/whatsapp` — Twilio inbound WhatsApp webhook (form-encoded POST).

Customer context and qualification data are stored in `calls.db`; permitted voice audio samples are stored in `recordings/`. Existing databases are migrated automatically with a `channel` column.

## Conversation behavior

The LLM prompt is designed to collect name, property requirement, budget, interest level, and callback time; preserve context; clarify contradictory information; recognize requirement changes; answer unrelated questions briefly; and switch between English and Tamil. Lead scoring is configurable in `rules.json`.

## 15 test conversation scenarios

1. **Inbound voice greeting:** customer starts with “Hi”; Asha greets and asks what property they need.
2. **Outbound voice follow-up:** Asha opens with the saved customer name and asks whether it is a good time.
3. **Name extraction:** customer says “My name is Priya”; name is stored.
4. **Short contextual answer:** after asking for a name, customer replies only “Priya”; name is stored.
5. **Budget extraction:** customer says “Around 55 lakhs”; budget is stored as ₹5,500,000.
6. **Requirement extraction:** customer asks for a “2 BHK apartment”; requirement is stored.
7. **Interest qualification:** customer says they are ready to buy soon; interest becomes high.
8. **Callback scheduling:** customer says “Tomorrow at 5 PM”; callback preference is stored.
9. **Language switch:** customer asks to continue in Tamil; agent responds in Tamil.
10. **Mid-call requirement change:** customer changes from 2 BHK apartment to a villa; agent acknowledges and updates the requirement after clarification.
11. **Contradictory budget:** customer first says 50 lakhs and later says 70 lakhs; agent asks which is correct before overwriting.
12. **Unrelated question:** customer asks about office location; agent answers only if configured/known, avoids inventing details, then resumes qualification.
13. **Interruption:** customer speaks while Asha is speaking; browser TTS is cancelled and the latest customer turn is handled.
14. **Silence and recovery:** customer stays silent; agent prompts again and marks the call failed after repeated silence.
15. **WhatsApp continuity:** customer sends a WhatsApp message, receives an AI reply, and a later message reuses saved customer context and qualification data.

These are acceptance scenarios to execute during your demo; they are not claims that external Twilio credentials or a public WhatsApp sender have already been provisioned.

## Important scope notes

- Browser voice calls are simulated in the web app; they do not dial the public telephone network. Real outbound/inbound WhatsApp messaging is supported through Twilio after configuration.
- Real telephone calling requires a telephony provider integration (for example, Twilio Voice) and is not activated by the WhatsApp setup alone.
- Do not commit `.env`, API keys, recordings, or customer personal data to source control.
