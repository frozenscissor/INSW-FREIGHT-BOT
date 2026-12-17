async def fetch_insw_live(hs_code: str) -> str:
    print(f"[1] Starting Playwright for HS {hs_code}...", flush=True)
    captured_json = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"]
        )
        page = await browser.new_page()

        # Tangkap response JSON dari backend INSW saat pencarian berlangsung
        async def handle_response(response):
            try:
                if "insw.go.id" in response.url and "json" in response.headers.get("content-type", ""):
                    if response.status == 200:
                        data = await response.text()
                        if len(data) > 50 and any(k in data.lower() for k in ["bm", "ppn", "pph", "lartas", "tarif", hs_code]):
                            captured_json.append(f"URL: {response.url}\n{data[:3000]}")
            except Exception:
                pass

        page.on("response", handle_response)

        await page.goto(f"https://www.insw.go.id/intr?keyword={hs_code}", timeout=45000)
        await page.wait_for_timeout(4000)

        # Jika kolom pencarian masih kosong, isi manual lalu tekan Enter
        search_box = page.locator("input[type='text']").first
        if await search_box.count() > 0:
            await search_box.fill(hs_code)
            await search_box.press("Enter")
            await page.wait_for_timeout(4000)

        # Coba klik baris HS code atau tombol Detail / Lihat / Selengkapnya
        for selector in [
            page.get_by_text("Detail", exact=False).first,
            page.get_by_text("Lihat", exact=False).first,
            page.get_by_text(hs_code, exact=False).last,
        ]:
            try:
                if await selector.count() > 0:
                    await selector.click(timeout=3000)
                    await page.wait_for_timeout(3000)
                    break
            except Exception:
                continue

        # Coba klik tab Informasi Tarif & Regulasi/Lartas jika berbentuk tab
        for tab_name in ["Tarif", "Lartas", "Regulasi", "Impor"]:
            try:
                tab = page.get_by_text(tab_name, exact=False).first
                if await tab.count() > 0:
                    await tab.click(timeout=2000)
                    await page.wait_for_timeout(1500)
            except Exception:
                continue

        page_text = await page.inner_text("body")
        await browser.close()

        combined = page_text[:6000]
        if captured_json:
            combined += "\n\n--- CAPTURED API JSON ---\n" + "\n\n".join(captured_json[:3])

        print(f"[2] Scraped {len(combined)} chars (JSON hits: {len(captured_json)}).", flush=True)
        return combined[:12000]
