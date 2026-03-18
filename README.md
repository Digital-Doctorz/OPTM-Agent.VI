# OPTM Healthcare - AI Voice Receptionist

AI-powered voice receptionist for OPTM Healthcare Ayurvedic Pain Management Clinic.
Handles inbound phone calls in 11 Indian languages using Sarvam AI + LiveKit + VoBiz SIP.

## Architecture

```
Caller dials VoBiz number (+91...)
        │
        ▼
   ┌─────────┐     SIP INVITE     ┌──────────┐
   │  VoBiz  │ ──────────────────► │ LiveKit  │
   │  SIP    │                     │  Cloud   │
   └─────────┘                     └────┬─────┘
                                        │
                            Dispatch to room
                                        │
                                        ▼
                                ┌───────────────┐
                                │  OPTM Voice   │
                                │  Receptionist │
                                │    Agent      │
                                └───┬───┬───┬───┘
                                    │   │   │
                    ┌───────────────┘   │   └───────────────┐
                    ▼                   ▼                   ▼
            ┌─────────────┐    ┌──────────────┐    ┌─────────────┐
            │ Sarvam      │    │ OpenAI       │    │ Sarvam      │
            │ Saaras v3   │    │ GPT-4o       │    │ Bulbul v3   │
            │ (STT)       │    │ (LLM Brain)  │    │ (TTS)       │
            │ 11 languages│    │              │    │ 35+ voices  │
            └─────────────┘    └──────────────┘    └─────────────┘
```

## Features

- **11 Indian Languages**: Auto-detects Hindi, Bengali, Tamil, Telugu, Gujarati, Kannada, Malayalam, Marathi, Punjabi, Odia, and English (Indian accent)
- **Natural Voice**: Powered by Sarvam Bulbul v3 - highest-rated TTS for Indian telephony
- **Appointment Booking**: Books appointments with optional Google Calendar integration
- **FAQ Handling**: Answers common questions about clinic hours, services, fees, location
- **Caller Info Collection**: Captures patient name, phone, pain area, reason for calling
- **Human Transfer**: Escalates to real staff when needed
- **Returning Caller Recognition**: Greets returning callers by name

## Prerequisites

- Python 3.9+
- [LiveKit Cloud](https://cloud.livekit.io) account (free tier available)
- [Sarvam AI](https://dashboard.sarvam.ai) API key (free tier: 10K chars/day)
- [OpenAI](https://platform.openai.com) API key
- [VoBiz](https://vobiz.ai) account with SIP trunk and Indian DID number

## Quick Start

### Step 1: Clone and Install

```bash
# Clone / copy the project
cd optm-voice-receptionist

# Create virtual environment
python -m venv venv
source venv/bin/activate  # Linux/Mac
# venv\Scripts\activate   # Windows

# Install dependencies
pip install -r requirements.txt
```

### Step 2: Get API Keys

| Service | Sign Up | What You Need |
|---------|---------|---------------|
| LiveKit Cloud | https://cloud.livekit.io | URL, API Key, API Secret |
| Sarvam AI | https://dashboard.sarvam.ai | API Key |
| OpenAI | https://platform.openai.com | API Key |
| VoBiz | https://vobiz.ai | SIP domain, username, password, phone number |

### Step 3: Configure Environment

```bash
cp .env.example .env.local
# Edit .env.local with your actual credentials
nano .env.local
```

### Step 4: Update Clinic Information

Edit `data/clinic_info.py` with your actual clinic details:
- Address, phone, email
- Working hours
- Services offered
- Consultation fees
- FAQ answers

### Step 5: Set Up LiveKit Inbound Trunk

```bash
python setup_inbound.py
```

This creates:
1. An **inbound SIP trunk** in LiveKit Cloud (linked to your VoBiz number)
2. A **dispatch rule** that routes calls to the receptionist agent

### Step 6: Configure VoBiz

After running `setup_inbound.py`, it will print your **LiveKit SIP endpoint**.

1. Log into [VoBiz Dashboard](https://vobiz.ai)
2. Go to **SIP Trunks** → Select your trunk
3. Set **Primary URI** to: `sip:YOUR-PROJECT.sip.livekit.cloud`
4. Link your Indian phone number to this trunk

### Step 7: Run the Agent

```bash
# Development mode (auto-reload on code changes)
python agent.py dev

# Test via microphone (no phone needed)
python agent.py console

# Production mode
python agent.py start
```

### Step 8: Test

1. Call your VoBiz Indian phone number
2. The agent will greet you: "Namaste! Welcome to OPTM Healthcare..."
3. Try: "I want to book an appointment" or "What are your timings?"

## File Structure

```
optm-voice-receptionist/
├── agent.py                  # Main voice receptionist agent
├── setup_inbound.py          # One-time LiveKit SIP trunk setup
├── requirements.txt          # Python dependencies
├── .env.example              # Environment template
├── .env.local                # Your actual credentials (DO NOT COMMIT)
├── data/
│   ├── __init__.py
│   ├── clinic_info.py        # Clinic details, services, FAQs
│   ├── bookings.json         # Auto-created: appointment records
│   └── callers.json          # Auto-created: caller records
│   └── gcal_token.json       # Auto-created: Google Calendar token
└── tools/
    ├── __init__.py
    ├── appointment.py         # Appointment booking (Google Calendar)
    ├── caller_info.py         # Caller info collection & lookup
    └── transfer.py            # Human call transfer
```

## Configuration

### Voice Selection (Bulbul v3 Speakers)

Set `TTS_SPEAKER` in `.env.local`:

**Female Voices**: priya, simran, ishita, kavya, ritu, neha, pooja, shreya, roopa, amelia, sophia, tanya, shruti, suhani, kavitha, rupali

**Male Voices**: shubh, aditya, rahul, rohan, amit, dev, ratan, varun, manan, sumit, kabir, aayan, ashutosh, advait, anand, tarun, sunny, mani, gokul, vijay, mohit, rehan, soham

### Language Configuration

Set `DEFAULT_TTS_LANGUAGE` in `.env.local`:

| Language | Code |
|----------|------|
| Hindi | `hi-IN` |
| Bengali | `bn-IN` |
| Tamil | `ta-IN` |
| Telugu | `te-IN` |
| Gujarati | `gu-IN` |
| Kannada | `kn-IN` |
| Malayalam | `ml-IN` |
| Marathi | `mr-IN` |
| Punjabi | `pa-IN` |
| Odia | `od-IN` |
| English (Indian) | `en-IN` |

> **Note**: STT (speech recognition) auto-detects the caller's language. The TTS language setting determines the response language. For a true multilingual agent, you can modify the agent to dynamically set TTS language based on detected STT language.

### Google Calendar Setup (Optional)

For real appointment booking via Google Calendar:

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project or select existing
3. Enable **Google Calendar API**
4. Create **OAuth 2.0 credentials** (Desktop application)
5. Download `credentials.json` to the project root
6. Set `GOOGLE_CALENDAR_ID` in `.env.local`
7. On first run, a browser will open for authorization

Without Google Calendar, appointments are saved to `data/bookings.json` for manual processing.

## Deployment Options

### Option 1: LiveKit Cloud (Recommended)

```bash
# Install LiveKit CLI
# See: https://docs.livekit.io/home/cli/

# Deploy to LiveKit Cloud
lk agent deploy
```

### Option 2: Self-Hosted (Raspberry Pi / VPS)

```bash
# Run as a background service
python agent.py start &

# Or use systemd (Linux)
sudo nano /etc/systemd/system/optm-receptionist.service
```

Example systemd service:
```ini
[Unit]
Description=OPTM Healthcare Voice Receptionist
After=network.target

[Service]
Type=simple
User=pi
WorkingDirectory=/home/pi/optm-voice-receptionist
EnvironmentFile=/home/pi/optm-voice-receptionist/.env.local
ExecStart=/home/pi/optm-voice-receptionist/venv/bin/python agent.py start
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable optm-receptionist
sudo systemctl start optm-receptionist
```

## Cost Estimates (Monthly)

| Service | Free Tier | Estimated Cost (~500 calls/month) |
|---------|-----------|-----------------------------------|
| LiveKit Cloud | 5,000 participant-mins | ~$15-25 |
| Sarvam AI | 10K chars/day | ~$10-20 (pay-as-you-go) |
| OpenAI GPT-4o | Pay-per-token | ~$5-15 |
| VoBiz | Trial credits | ~$10-20 (DID + per-min) |
| **Total** | | **~$40-80/month** |

## Troubleshooting

### Agent doesn't answer calls
- Verify `python agent.py dev` is running
- Check LiveKit inbound trunk matches VoBiz number
- Verify VoBiz Primary URI points to your LiveKit SIP endpoint
- Check logs: `python agent.py dev` shows detailed logs

### No audio / garbled audio
- Ensure `SARVAM_API_KEY` is valid
- Ensure `OPENAI_API_KEY` is valid
- Check VoBiz trunk is using correct codec (G.711 recommended)

### Agent speaks wrong language
- Set `DEFAULT_TTS_LANGUAGE` in `.env.local`
- STT auto-detects language; TTS follows `DEFAULT_TTS_LANGUAGE`

### 408 Timeout on calls
- Verify agent is running and registered with LiveKit
- Check VoBiz Primary URI matches LiveKit SIP endpoint exactly
- Check network connectivity

## Resources

- [Sarvam AI Docs](https://docs.sarvam.ai) - STT/TTS API reference
- [Sarvam + LiveKit Guide](https://docs.sarvam.ai/api-reference-docs/integration/build-voice-agent-with-live-kit)
- [LiveKit Voice Agent Quickstart](https://docs.livekit.io/agents/start/voice-ai/)
- [LiveKit SIP Trunk Setup](https://docs.livekit.io/telephony/start/sip-trunk-setup/)
- [VoBiz Documentation](https://vobiz.ai)
- [LiveKit + VoBiz Tutorial (YouTube)](https://www.youtube.com/watch?v=PlK1QXk1-zI)
- [Bulbul V3 Announcement](https://www.sarvam.ai/blogs/bulbul-v3)

## License

Private - OPTM Healthcare
```
