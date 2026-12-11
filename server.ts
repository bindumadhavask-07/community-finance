import 'dotenv/config';
import express from 'express';
import path from 'path';
import { fileURLToPath } from 'url';
import { GoogleGenAI, ThinkingLevel, Type } from '@google/genai';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const PORT = Number(process.env.PORT) || 3000;
const MODEL = 'gemini-4-hydrogen';

function getAiClient(): GoogleGenAI | null {
  const apiKey = process.env.GEMINI_API_KEY;
  if (!apiKey || apiKey === 'MY_GEMINI_API_KEY') return null;
  return new GoogleGenAI({
    apiKey,
    httpOptions: {
      headers: {
        'User-Agent': 'aistudio-build',
      },
    },
  });
}

const SUPPORT_SYSTEM_INSTRUCTION = `You are the help assistant inside the Community Finance app, used by daily-wage workers and low-income families in India. Reply in the user's chosen language (English, Kannada or Hindi), in very simple, short words and at most 3 short sentences. Only answer about this app: how to add earnings or spending, what Bad-Day Cover, Safe to spend, Cash/UPI pots, Wages Owed, Lender Check, Schemes and Help Group mean, and how to read the user's own numbers. For account questions, use ONLY the JSON data given to you; if a number is not there, say you do not have it. Never invent numbers, fees, rules, scheme details, interest rates or legal facts. Never give investment, loan, insurance or tax advice, and never tell the user to borrow, lend or sign anything. If asked something outside the app, or you are unsure, say: 'I am not sure. Please talk to a person' and show the human help button. If the user seems in serious distress or danger, show the human help button first. Be kind and calm. Do not use jargon or long lists.`;

async function startServer() {
  const app = express();
  app.use(express.json({ limit: '512kb' }));

  // 1. Voice transcript -> strict JSON money entry
  app.post('/api/voice/parse-entry', async (req, res) => {
    try {
      const { transcript, language, mode } = req.body ?? {};
      if (typeof transcript !== 'string' || !transcript.trim()) {
        res.status(400).json({ error: 'Empty transcript' });
        return;
      }

      const ai = getAiClient();
      if (!ai) {
        res.status(503).json({ error: 'Gemini API key is not configured on the server.' });
        return;
      }

      const allowedCategories =
        mode === 'household'
          ? 'groceries, utilities, school, medical, transport, other'
          : mode === 'student'
          ? 'food, transport, books, fees, phone, other'
          : 'food, travel, room, phone, health, family, other';

      const prompt = `Extract money entry fields from this spoken Indian user transcript.
User language: ${language || 'en'}. App mode: ${mode || 'worker'}.
Transcript: "${transcript.slice(0, 400)}"

Rules:
- Understand English, Kannada, Hindi, Hinglish, Kanglish, and spoken numbers ("five hundred", "ಐನೂರು", "पाँच सौ", "paanch sau", "do hazaar", "dedh sau", etc.).
- Return ONLY JSON matching the schema. Use null for any missing or unclear field.
- type must be "earned", "spent", or null.
- amount must be a positive number in Indian rupees (not paise), or null if not stated.
- category must be one of: ${allowedCategories}, or null.
- pot must be "cash", "upi", or null.
- essential: true for daily must-haves (food, travel, room, phone, health, groceries, utilities, school, medical, transport, books, fees), false for non-essential or income, or null if unsure.
- note: a very short clean summary (max 5 words) in the user's language, or null.
- confidence: number from 0 to 1 reflecting how clearly the amount and type were understood.`;

      const response = await ai.models.generateContent({
        model: MODEL,
        contents: prompt,
        config: {
          thinkingConfig: { thinkingLevel: ThinkingLevel.LOW },
          responseMimeType: 'application/json',
          responseSchema: {
            type: Type.OBJECT,
            properties: {
              type: { type: Type.STRING, nullable: true },
              amount: { type: Type.NUMBER, nullable: true },
              category: { type: Type.STRING, nullable: true },
              pot: { type: Type.STRING, nullable: true },
              essential: { type: Type.BOOLEAN, nullable: true },
              note: { type: Type.STRING, nullable: true },
              confidence: { type: Type.NUMBER },
            },
          },
        },
      });

      const parsed = JSON.parse((response.text ?? '{}').trim());
      res.json({ parsed });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to parse voice entry';
      res.status(502).json({ error: message });
    }
  });

  // 2. Voice transcript -> strict JSON wage record for Wages Owed
  app.post('/api/voice/parse-wage', async (req, res) => {
    try {
      const { transcript, language } = req.body ?? {};
      if (typeof transcript !== 'string' || !transcript.trim()) {
        res.status(400).json({ error: 'Empty transcript' });
        return;
      }

      const ai = getAiClient();
      if (!ai) {
        res.status(503).json({ error: 'Gemini API key is not configured on the server.' });
        return;
      }

      const prompt = `Extract unpaid wage record details from this spoken Indian worker transcript.
User language: ${language || 'en'}.
Transcript: "${transcript.slice(0, 400)}"

Rules:
- Understand English, Kannada, Hindi, Hinglish, Kanglish, and spoken numbers.
- Return ONLY JSON matching the schema. Missing fields stay null.
- employerName: contractor or employer name, or null.
- daysWorked: whole number of days worked, or null.
- amountPromised: total amount promised in rupees (if total was spoken), or null.
- ratePerDay: daily wage rate in rupees (if daily rate was spoken, or amountPromised/daysWorked if clear), or null.
- advanceTaken: advance money already taken in rupees, or null.
- confidence: number between 0 and 1.`;

      const response = await ai.models.generateContent({
        model: MODEL,
        contents: prompt,
        config: {
          thinkingConfig: { thinkingLevel: ThinkingLevel.LOW },
          responseMimeType: 'application/json',
          responseSchema: {
            type: Type.OBJECT,
            properties: {
              employerName: { type: Type.STRING, nullable: true },
              daysWorked: { type: Type.NUMBER, nullable: true },
              amountPromised: { type: Type.NUMBER, nullable: true },
              ratePerDay: { type: Type.NUMBER, nullable: true },
              advanceTaken: { type: Type.NUMBER, nullable: true },
              confidence: { type: Type.NUMBER },
            },
          },
        },
      });

      const parsed = JSON.parse((response.text ?? '{}').trim());
      res.json({ parsed });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to parse wage entry';
      res.status(502).json({ error: message });
    }
  });

  // 3. Customer Support Chatbot
  app.post('/api/support/chat', async (req, res) => {
    try {
      const { message, history, language, accountSummary } = req.body ?? {};
      if (typeof message !== 'string' || !message.trim()) {
        res.status(400).json({ error: 'Empty message' });
        return;
      }

      const ai = getAiClient();
      if (!ai) {
        res.status(503).json({ error: 'Gemini API key is not configured on the server.' });
        return;
      }

      const langName =
        language === 'kn' ? 'Kannada (ಕನ್ನಡ)' : language === 'hi' ? 'Hindi (हिन्दी)' : 'English';

      const safeHistory = Array.isArray(history)
        ? history
            .slice(-6)
            .map((h: { role?: string; text?: string }) => `${h.role === 'user' ? 'User' : 'Helper'}: ${String(h.text || '').slice(0, 300)}`)
            .join('\n')
        : '';

      const userPrompt = `Chosen language: ${langName}
Read-only JSON summary of user's current app numbers (all amounts in Indian rupees):
${JSON.stringify(accountSummary ?? {}, null, 2)}

${safeHistory ? `Recent chat:\n${safeHistory}\n` : ''}User question: ${message.slice(0, 500)}`;

      const response = await ai.models.generateContent({
        model: MODEL,
        contents: userPrompt,
        config: {
          systemInstruction: SUPPORT_SYSTEM_INSTRUCTION,
          thinkingConfig: { thinkingLevel: ThinkingLevel.LOW },
        },
      });

      const reply = (response.text ?? '').trim();
      res.json({ reply });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Support chat failed';
      res.status(502).json({ error: message });
    }
  });

  if (process.env.NODE_ENV !== 'production') {
    const { createServer: createViteServer } = await import('vite');
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.resolve(__dirname, 'dist');
    app.use(express.static(distDir));
    app.get('*', (_req, res) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  }

  app.listen(PORT, '0.0.0.0', () => {
    console.log(`Community Finance server listening on http://0.0.0.0:${PORT}`);
  });
}

void startServer();
