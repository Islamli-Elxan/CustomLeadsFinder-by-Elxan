# Leadfinder

Automated lead generation for SMEs in Azerbaijan: collect businesses from Google Maps (Places API), analyze websites, score leads, and export to Excel.

## Setup

1. Install Python dependencies:

   ```bash
   pip install -r requirements.txt
   ```

2. **Playwright (for Instagram bio website extraction):** After installing requirements, run:

   ```bash
   playwright install
   ```

   Or only Chromium:

   ```bash
   playwright install chromium
   ```

   If you disable Instagram bio extraction with `--no-instagram-bio-website`, Playwright is not required.

3. Set your Google Maps API key (Places API enabled):

   ```bash
   set GOOGLE_MAPS_API_KEY=your_key_here
   ```

## Run

```bash
python -m leadfinder.main
```

Optional: `--no-instagram-bio-website` disables extracting website links from Instagram bios (no Playwright needed).

## Output

Excel file with columns including Business Name, Phone, Address, Website, Instagram, **Website From Instagram Bio**, Lead Score, Reason For Lead, etc.
