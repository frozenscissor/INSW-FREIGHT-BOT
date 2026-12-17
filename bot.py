import os
import re
import traceback
from anthropic import Anthropic
from playwright.async_api import async_playwright
from telegram import Update
from telegram.ext import Application, MessageHandler, filters, ContextTypes

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
ANTHROPIC_API_KEY = os.environ["ANTHROPIC_API_KEY"]

claude = Anthropic(api_key=ANTHROPIC_API_KEY)

SYSTEM_PROMPT = """You are an Indonesian Customs (Kepabeanan) & International Freight Assistant on Telegram.
When provided with raw INSW INTR text, summarize cleanly for mobile Telegram:
• HS Code & Uraian Barang (ID/EN)
• Tariffs: BM MFN, PPN, PPh Pasal 22 (API / Non-API) + PMK legal basis
• Regulasi Impor (Lartas): required permits (PI, LS, Pertek, Postel/SDPPI, SNI, BPOM), issuing ministry, Border vs Post-Border, regulation number — or "Bebas Lartas Impor".
When asked for shipping costs, show Ocean FCL, Ocean LCL, Air Freight ranges (USD) + transit days + insurance (~0.5-1%, min $50), and if importing into Indonesia, calculate BM+PPN+PPh on CIF."""

async def fetch_insw_live(hs_code: str) -> str:
    print(f"[1] Starting Playwright for HS {hs_code}...", flush=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"]
        )
        page = await browser.new_page()
        await page.goto("https://www.insw.go.id/intr", timeout=45000)
        await page.wait_for_timeout(3000)

        search_box = page.locator("input[type='text']").first
        await search_box.fill(hs_code)
        await search_box.press("Enter")
        await page.wait_for_timeout(4000)

        detail_btn = page.get_by_text("Detail", exact=False).first
        if await detail_btn.count() > 0:
            await detail_btn.click()
            await page.wait_for_timeout(3000)

        text = await page.inner_text("body")
        await browser.close()
        print(f"[2] Scraped {len(text)} chars from INSW.", flush=True)
        return text[:10000]

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_text = update.message.text.strip()
    digits = re.sub(r"[^0-9]", "", user_text)
    await update.message.chat.send_action("typing")

    if 4 <= len(digits) <= 8 and len(user_text.replace(".", "").replace(" ", "")) <= 10:
        status = await update.message.reply_text(
            f"🔍 Looking up HS {digits} live on insw.go.id/intr...",
            disable_web_page_preview=True,
        )
    else:
        status = await update.message.reply_text("⏳ Calculating shipping estimate...")

    try:
        if 4 <= len(digits) <= 8 and len(user_text.replace(".", "").replace(" ", "")) <= 10:
            raw_insw = await fetch_insw_live(digits)
            prompt = (
                f"Here is the live scraped data from https://www.insw.go.id/intr for HS code {digits}:\n\n"
                f"{raw_insw}\n\nSummarize the tariffs (BM MFN, PPN, PPh 22) and Regulasi Impor (Lartas)."
            )
        else:
            prompt = user_text

        print("[3] Calling Claude API...", flush=True)
        response = claude.messages.create(
            model="claude-haiku-5-5",
            max_tokens=1200,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": prompt}],
        )
        reply_text = "".join(b.text for b in response.content if hasattr(b, "text"))
        print("[4] Replying to Telegram.", flush=True)
        await status.edit_text(reply_text[:4096], disable_web_page_preview=True)

    except Exception as e:
        traceback.print_exc()
        await status.edit_text(f"❌ Error: {e}", disable_web_page_preview=True)

if __name__ == "__main__":
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    print("Bot is running...", flush=True)
    app.run_polling()
