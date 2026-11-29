import { timingSafeEqual } from 'node:crypto';

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  if (req.method !== 'POST') return res.status(405).json({ delivered: false });
  const provided = Buffer.from(req.headers.authorization || '');
  const expected = Buffer.from('Bearer ' + (process.env.CLIENT_KEY || ''));
  if (!process.env.CLIENT_KEY || provided.length !== expected.length ||
      !timingSafeEqual(provided, expected)) return res.status(401).json({ delivered: false });
  if (!process.env.BOT_TOKEN || !process.env.CHAT_ID) return res.status(503).json({ delivered: false });
  const test = req.body?.event === 'test';
  if (!test && req.body?.event !== 'token') return res.status(400).json({ delivered: false });
  const text = test ? '🔔 <b>Проверка связи</b>\nУведомления TokenFarm подключены.' :
    '🪙 <b>Выпал пиратский жетон!</b>\nFortnite показал награду «Доступ к пиратскому магазину».';
  try {
    const response = await fetch('https://api.telegram.org/bot' + process.env.BOT_TOKEN + '/sendMessage', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ chat_id: process.env.CHAT_ID, text, parse_mode: 'HTML' }),
      signal: AbortSignal.timeout(8000)
    });
    const answer = await response.json();
    return res.status(answer.ok ? 200 : 502).json({ delivered: answer.ok === true });
  } catch { return res.status(503).json({ delivered: false }); }
}
