# ULTRA AI AGENT V4.0 — APK Ready (Voice + Phone Actions + 24/7 WhatsApp)

यह **V4.0 वर्ज़न** खास तौर पर **मोबाइल से बिना PC के APK बनाने** और फोन के ज़्यादा से ज़्यादा काम वॉइस/चैट से करवाने के लिए अपग्रेड किया गया है।

## V4.0 में क्या नया और क्या Fix हुआ
1. **APK Build Bug Fixes:** पुराने ZIP में `android/gradle.properties` की टूटी हुई लाइनें और Gradle version mismatch ठीक कर दिए गए हैं (Gradle `8.9` + Java `17`), ताकि GitHub Actions पर पहली बार में ही `app-debug.apk` बन जाए।
2. **नए Phone Actions (ऐप के अंदर):**
   - **ऐप्स खोलना (`open_app`):** *"Instagram खोलो"*, *"Camera खोलो"*, *"Maps खोलो"*, *"Settings खोलो"*, *"Gmail खोलो"*
   - **कैलेंडर इवेंट (`create_event`):** *"कल मीटिंग का इवेंट बना दो"*
   - **ईमेल (`send_email`):** *"abc@gmail.com को छुट्टी का ईमेल लिखो"*
   - **अलार्म, टाइमर, कॉल, SMS, WhatsApp, YouTube, Google Search**
   - **Dashboard बटन:** ऐप के अंदर से ही एक टैप में अपना 24/7 क्लाउड डैशबोर्ड खोलें।
3. **बात Mode + Memory + 24/7 Cloud WhatsApp:** लगातार वॉइस बातचीत, पर्सनल मेमोरी (*"याद रखो..."*), और आपके सोने पर भी 24/7 WhatsApp Business Cloud API ऑटो-रिप्लाई + सुबह की रिपोर्ट।

## मोबाइल से APK कैसे बनाएं (बिना PC — 5 आसान Steps)
1. **ZIP Extract करें:** अपने फोन के File Manager में `ULTRA_AI_AGENT_V4_APK_Ready.zip` को extract करें।
2. **GitHub पर नई Repository बनाएं:** मोबाइल Chrome में `github.com` खोलें → **New Repository** (नाम रखें `ultra-ai-agent-v4`) → **Create repository**।
3. **सारी फाइलें Upload करें:** **uploading an existing file** पर टैप करके `ULTRA_AI_AGENT_V4` फोल्डर के अंदर की सारी फाइलें (`.github`, `android`, `backend`, `render.yaml`, `README_HI.md`) upload करके **Commit changes** करें।
4. **APK Build चलाएं:** Repository में ऊपर **Actions** टैब खोलें → **Build ULTRA AI AGENT V4 APK** → **Run workflow** पर टैप करें। (2–4 मिनट में हरा टिक आ जाएगा।)
5. **APK डाउनलोड और इंस्टॉल करें:** सफल हुए run पर टैप करें → नीचे **Artifacts** से **ULTRA-AI-AGENT-V4-APK** डाउनलोड करें → ZIP खोलकर `app-debug.apk` फोन में इंस्टॉल करें।

## Backend जोड़ना (24/7 AI दिमाग के लिए)
- `render.com` पर उसी GitHub repo से Web Service बनाएं (`rootDir: backend`, Build: `pip install -r requirements.txt`, Start: `uvicorn main:app --host 0.0.0.0 --port $PORT`)।
- `backend/.env.example` की keys (Gemini/OpenAI API key, Meta WhatsApp tokens, `OWNER_WHATSAPP_NUMBER`, `ADMIN_TOKEN`) Render के Environment में डालें।
- ऐप खोलकर ऊपर **Cloud Backend HTTPS URL** में अपना Render URL डालें—बस आपका V4 AI Agent APK तैयार है!
