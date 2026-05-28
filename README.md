# 📚 PhD Paper Organizer

**Your private, AI-powered research library — 100% in your Google Drive**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.32+-red.svg)](https://streamlit.io)

A beautiful, local-first desktop app that helps PhD students and researchers organize hundreds of PDFs with powerful AI features — all while keeping **full ownership** of their data in Google Drive.

---

## ✨ Key Features

### Core Organization
- **Google Drive Integration** — All PDFs and metadata stay in *your* Drive
- **Virtual Collections / Projects** — Organize without moving files
- **Advanced PDF Parsing** — OCR for scanned papers + DOI auto-fetch from Crossref
- **Multiple Views** — List, Grouped by Year, Timeline, Citation Network

### AI-Powered
- **Persistent Semantic Search** — Natural language queries using local ChromaDB vector database
- **AI Summaries** — One-click summaries with OpenAI, Claude, Gemini, or free local Ollama (llama3)
- **Citation Network** — Interactive graph showing who cites whom

### Productivity
- **Full Bulk Actions** — Select 20+ papers → add tags, collections, export, or delete in one click
- **Direct Zotero Sync** — One-click push to your Zotero library
- **Team Sharing** — Generate read-only share links for lab mates via Google Drive
- **Professional Export** — RIS, BibTeX, CSV (perfect for Zotero/Mendeley)

### Desktop Experience
- **True Desktop App** — Package into a single native executable
- **Dark Mode** — Beautiful modern UI that works great on mobile too
- **Persistent Settings** — API keys and preferences saved locally

---

## 🚀 Quick Start

### 1. Clone the repository
```bash
git clone https://github.com/YOUR_USERNAME/PhD-Paper-Organizer.git
cd PhD-Paper-Organizer
```

### 2. Install dependencies
```bash
pip install -r requirements.txt
```

### 3. Run the app
```bash
streamlit run app.py
```

### 4. First-time setup (one-time)
1. Create Google Cloud OAuth credentials (see detailed guide in app)
2. Authenticate with your Google account
3. The app automatically creates a `PhD_Research_Papers` folder in your Drive

---

## 🖥️ Make It a Real Desktop App

### Option A: Quick Executable (Recommended)
```bash
pip install pyinstaller
pyinstaller --onefile --windowed --icon=icon.ico --name "PhD-Paper-Organizer" app.py
```

The executable will be in the `dist/` folder.

### Option B: Full Installer (Windows)
Use [Inno Setup](https://jrsoftware.org/isinfo.php) with the generated `.exe`.

### Option C: macOS .dmg
Use `create-dmg` or follow the guide in the wiki.

---

## ⚙️ Advanced Setup

### For AI Features
- **Local (free)**: Install [Ollama](https://ollama.com) → `ollama run llama3`
- **Cloud**: Add your OpenAI / Anthropic / Google API key in the Settings tab

### For Zotero Sync
1. Get API key: https://www.zotero.org/settings/keys
2. Find your User ID in Zotero API documentation
3. Enter both in the **Settings** tab → one-click sync

### For Persistent Semantic Search
In the **Settings** tab, click **"Rebuild Vector Index"** once (takes 1-2 minutes).

---

## 📸 Screenshots

> **Coming soon** — beautiful screenshots will be added here

---

## 🤝 Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

1. Fork the project
2. Create your feature branch (`git checkout -b feature/AmazingFeature`)
3. Commit your changes (`git commit -m 'Add some AmazingFeature'`)
4. Push to the branch (`git push origin feature/AmazingFeature`)
5. Open a Pull Request

---

## 📄 License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.

---

## ❤️ Support

If this tool saves you time during your PhD, consider:
- ⭐ Starring the repo
- 🐛 Reporting bugs
- 💡 Suggesting new features
- ☕ Buying the maintainer a coffee (coming soon)

**Built with ❤️ for researchers who value privacy and control.**

---

*PhD Paper Organizer v4.0 — Your research, your data, your rules.*
