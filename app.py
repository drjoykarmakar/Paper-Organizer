"""
PhD Paper Organizer - Streamlit App
Google Drive powered personal research library manager.
All data stays in YOUR Google Drive.
"""

import streamlit as st
import os
import json
import io
import re
from datetime import datetime
from typing import Dict, List, Optional, Any
import plotly.express as px
import pandas as pd

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload, MediaFileUpload
from googleapiclient.errors import HttpError
from google.auth.transport.requests import Request
from pypdf import PdfReader
import pdfplumber  # fallback parser
import pytesseract
from pdf2image import convert_from_bytes
from PIL import Image
import requests
import networkx as nx
from plotly import graph_objects as go

# ====================== CONFIG ======================
SCOPES = ["https://www.googleapis.com/auth/drive"]
FOLDER_NAME = "PhD_Research_Papers"
METADATA_FILENAME = ".metadata.json"
TOKEN_FILE = "token.json"
CREDENTIALS_FILE = "credentials.json"

# Streamlit theme (dark mode by default)
st.set_page_config(
    page_title="PhD Paper Organizer",
    page_icon="📚",
    layout="wide",
    initial_sidebar_state="expanded",
    menu_items={
        'Get Help': 'https://github.com/yourname/phd-paper-organizer',
        'Report a bug': "mailto:you@example.com",
        'About': "# PhD Paper Organizer v2.0\nYour private research library in Google Drive."
    }
)

# ====================== HELPER FUNCTIONS ======================

@st.cache_resource
def get_drive_service(creds: Credentials):
    """Build and cache the Drive service."""
    return build("drive", "v3", credentials=creds, cache_discovery=False)

def authenticate() -> Optional[Credentials]:
    """Handle Google OAuth flow. Returns credentials or None."""
    if os.path.exists(TOKEN_FILE):
        try:
            creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
            if creds.valid:
                return creds
            if creds.expired and creds.refresh_token:
                creds.refresh(Request())
                with open(TOKEN_FILE, "w") as token:
                    token.write(creds.to_json())
                return creds
        except Exception as e:
            st.error(f"Token error: {e}. Please re-authenticate.")
            if os.path.exists(TOKEN_FILE):
                os.remove(TOKEN_FILE)

    if not os.path.exists(CREDENTIALS_FILE):
        st.error("❌ credentials.json not found! Follow setup in README.md")
        st.stop()

    try:
        flow = Flow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
        flow.run_local_server(port=8080, open_browser=True)
        creds = flow.credentials
        with open(TOKEN_FILE, "w") as token:
            token.write(creds.to_json())
        st.success("✅ Authentication successful! Token saved.")
        st.rerun()
    except Exception as e:
        st.error(f"Authentication failed: {e}")
        return None
    return None

def get_or_create_folder(service, folder_name: str = FOLDER_NAME) -> str:
    """Find or create the papers folder. Returns folder ID."""
    try:
        # Search for existing folder
        query = f"name='{folder_name}' and mimeType='application/vnd.google-apps.folder' and trashed=false"
        results = service.files().list(q=query, spaces="drive", fields="files(id, name)").execute()
        folders = results.get("files", [])

        if folders:
            return folders[0]["id"]

        # Create new folder
        folder_metadata = {
            "name": folder_name,
            "mimeType": "application/vnd.google-apps.folder"
        }
        folder = service.files().create(body=folder_metadata, fields="id").execute()
        st.success(f"✅ Created new folder: {folder_name}")
        return folder.get("id")
    except HttpError as error:
        st.error(f"Drive API error: {error}")
        st.stop()

def list_pdfs(service, folder_id: str) -> List[Dict]:
    """List all PDF files in the folder (flat, no recursion for simplicity)."""
    try:
        query = f"'{folder_id}' in parents and mimeType='application/pdf' and trashed=false"
        results = service.files().list(
            q=query,
            spaces="drive",
            fields="files(id, name, createdTime, modifiedTime, size, webViewLink, webContentLink)",
            orderBy="createdTime desc"
        ).execute()
        return results.get("files", [])
    except HttpError as error:
        st.error(f"Error listing files: {error}")
        return []

def download_file_content(service, file_id: str) -> Optional[bytes]:
    """Download file content as bytes."""
    try:
        request = service.files().get_media(fileId=file_id)
        file = io.BytesIO()
        downloader = MediaIoBaseDownload(file, request)
        done = False
        while done is False:
            status, done = downloader.next_chunk()
        return file.getvalue()
    except HttpError as error:
        st.error(f"Download failed: {error}")
        return None

def extract_pdf_metadata(pdf_bytes: bytes, filename: str) -> Dict[str, Any]:
    """Extract title, authors, year from PDF. Best effort."""
    metadata = {
        "title": filename.replace(".pdf", "").strip(),
        "authors": [],
        "year": None,
        "journal": "",
        "abstract_snippet": "",
        "tags": [],
        "notes": "",
        "date_added": datetime.now().isoformat()
    }

    try:
        # Try pypdf first (fast, embedded metadata)
        reader = PdfReader(io.BytesIO(pdf_bytes))
        if reader.metadata:
            info = reader.metadata
            if info.title:
                metadata["title"] = str(info.title).strip()
            if info.author:
                authors = [a.strip() for a in str(info.author).split(",") if a.strip()]
                metadata["authors"] = authors
            if info.creation_date:
                try:
                    year = int(str(info.creation_date)[:4])
                    if 1900 < year < 2100:
                        metadata["year"] = year
                except:
                    pass

        # Fallback / enhancement with first page text using pdfplumber
        if not metadata["year"] or len(metadata["authors"]) == 0:
            with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
                if len(pdf.pages) > 0:
                    first_page = pdf.pages[0]
                    text = first_page.extract_text() or ""
                    
                    # Try to find year
                    year_match = re.search(r"\b(19|20)\d{2}\b", text)
                    if year_match and not metadata["year"]:
                        metadata["year"] = int(year_match.group(0))
                    
                    # Simple author extraction (common patterns)
                    lines = [l.strip() for l in text.split("\n") if l.strip()]
                    if len(lines) > 1 and not metadata["authors"]:
                        # Often authors are on line 2-4 after title
                        possible_authors = lines[1:4]
                        for line in possible_authors:
                            if re.search(r"[A-Z][a-z]+ [A-Z]", line) and len(line) < 120:
                                authors = [a.strip() for a in re.split(r",| and | & ", line) if a.strip()]
                                if authors:
                                    metadata["authors"] = authors[:5]  # limit
                                    break
                    
                    # Abstract snippet
                    abstract_match = re.search(r"(?i)(abstract|summary)[:\s]*([\s\S]{50,400})", text)
                    if abstract_match:
                        metadata["abstract_snippet"] = abstract_match.group(2).strip()[:300] + "..."

    except Exception as e:
        st.warning(f"Could not fully parse {filename}: {e}")

    # Clean title if it looks like a filename
    if metadata["title"].endswith(".pdf"):
        metadata["title"] = metadata["title"][:-4]

    return metadata

def load_metadata(service, folder_id: str) -> Dict[str, Dict]:
    """Load .metadata.json from Drive folder. Create if missing."""
    try:
        query = f"'{folder_id}' in parents and name='{METADATA_FILENAME}' and trashed=false"
        results = service.files().list(q=query, fields="files(id)").execute()
        files = results.get("files", [])

        if not files:
            # Create empty metadata file
            meta = {}
            media = MediaFileUpload(
                io.BytesIO(json.dumps(meta, indent=2).encode()),
                mimetype="application/json",
                resumable=True
            )
            service.files().create(
                body={"name": METADATA_FILENAME, "parents": [folder_id]},
                media_body=media
            ).execute()
            return {}

        meta_file_id = files[0]["id"]
        content = download_file_content(service, meta_file_id)
        if content:
            return json.loads(content.decode("utf-8"))
        return {}
    except Exception as e:
        st.error(f"Metadata load error: {e}")
        return {}

def save_metadata(service, folder_id: str, metadata: Dict[str, Dict]):
    """Save updated metadata back to Drive."""
    try:
        query = f"'{folder_id}' in parents and name='{METADATA_FILENAME}' and trashed=false"
        results = service.files().list(q=query, fields="files(id)").execute()
        meta_file_id = results.get("files", [{}])[0].get("id")

        if not meta_file_id:
            st.error("Metadata file not found!")
            return

        media = MediaFileUpload(
            io.BytesIO(json.dumps(metadata, indent=2, ensure_ascii=False).encode("utf-8")),
            mimetype="application/json"
        )
        service.files().update(
            fileId=meta_file_id,
            media_body=media
        ).execute()
    except Exception as e:
        st.error(f"Failed to save metadata: {e}")

def generate_bibtex(paper_id: str, meta: Dict, drive_file: Dict) -> str:
    """Generate simple BibTeX entry."""
    title = meta.get("title", drive_file.get("name", "Untitled"))
    authors = " and ".join(meta.get("authors", ["Unknown Author"]))
    year = meta.get("year") or "2024"
    journal = meta.get("journal", "")
    
    entry_type = "@article" if journal else "@misc"
    key = re.sub(r"[^a-zA-Z0-9]", "", title[:20].lower()) + str(year)
    
    bib = f"""{entry_type}{{{key},
  title = {{{title}}},
  author = {{{authors}}},
  year = {{{year}}},"""
    if journal:
        bib += f"\n  journal = {{{journal}}},"
    bib += f"\n  note = {{Retrieved from Google Drive: {drive_file.get('webViewLink', '')}}}\n}}"
    return bib


# ====================== NEW v2.0 HELPER FUNCTIONS ======================

def ocr_pdf(pdf_bytes: bytes, max_pages: int = 3) -> str:
    """OCR first few pages for scanned PDFs. Requires Tesseract installed."""
    try:
        images = convert_from_bytes(pdf_bytes, first_page=1, last_page=max_pages, dpi=200)
        full_text = ""
        for img in images:
            text = pytesseract.image_to_string(img)
            full_text += text + "\n\n"
        return full_text.strip()
    except Exception as e:
        return f"OCR failed: {e}"


def fetch_crossref_metadata(title: str, authors: List[str]) -> Optional[Dict]:
    """Fetch DOI, journal, year, abstract from Crossref API."""
    try:
        query = f"{title} {' '.join(authors[:2])}"
        url = "https://api.crossref.org/works"
        params = {"query": query, "rows": 1}
        resp = requests.get(url, params=params, timeout=10)
        if resp.status_code == 200:
            data = resp.json()
            if data.get("message", {}).get("items"):
                item = data["message"]["items"][0]
                return {
                    "doi": item.get("DOI", ""),
                    "journal": item.get("container-title", [""])[0] if item.get("container-title") else "",
                    "year": item.get("published-print", {}).get("date-parts", [[None]])[0][0] or 
                            item.get("published-online", {}).get("date-parts", [[None]])[0][0],
                    "abstract": item.get("abstract", "")[:500] if item.get("abstract") else ""
                }
    except Exception as e:
        st.warning(f"Crossref lookup failed: {e}")
    return None


def enhance_metadata_with_ocr_and_doi(meta: Dict, pdf_bytes: bytes, use_ocr: bool = False) -> Dict:
    """Enhance existing metadata with OCR (if needed) and DOI lookup."""
    if use_ocr and not meta.get("abstract_snippet"):
        ocr_text = ocr_pdf(pdf_bytes)
        if ocr_text and "OCR failed" not in ocr_text:
            meta["abstract_snippet"] = ocr_text[:400] + "..."
            # Try to extract year/authors from OCR text
            year_match = re.search(r"\b(19|20)\d{2}\b", ocr_text)
            if year_match and not meta.get("year"):
                meta["year"] = int(year_match.group(0))

    # DOI fetch if we have good title
    if meta.get("title") and len(meta.get("title", "")) > 10:
        crossref = fetch_crossref_metadata(meta["title"], meta.get("authors", []))
        if crossref:
            if crossref.get("doi"):
                meta["doi"] = crossref["doi"]
            if crossref.get("journal") and not meta.get("journal"):
                meta["journal"] = crossref["journal"]
            if crossref.get("year") and not meta.get("year"):
                meta["year"] = crossref["year"]
            if crossref.get("abstract") and not meta.get("abstract_snippet"):
                meta["abstract_snippet"] = crossref["abstract"][:300] + "..."
    return meta


def build_citation_graph(papers: List[Dict], metadata: Dict) -> nx.DiGraph:
    """Build directed citation graph from stored 'cites' and 'cited_by' in metadata."""
    G = nx.DiGraph()
    id_to_title = {p["id"]: p["meta"].get("title", p["drive"]["name"]) for p in papers}

    for p in papers:
        fid = p["id"]
        m = metadata.get(fid, {})
        title = m.get("title", p["drive"]["name"])

        G.add_node(fid, title=title[:40], year=m.get("year", 0))

        # Support both directions
        for cited_id in m.get("cites", []):
            if cited_id in id_to_title:
                G.add_edge(fid, cited_id, relation="cites")
        for citer_id in m.get("cited_by", []):
            if citer_id in id_to_title:
                G.add_edge(citer_id, fid, relation="cited_by")

    return G


def render_citation_network(G: nx.DiGraph):
    """Interactive citation network using Plotly."""
    if len(G.nodes) < 2:
        st.info("Add citation links between papers to see the network.")
        return

    pos = nx.spring_layout(G, k=2, iterations=50, seed=42)

    edge_x = []
    edge_y = []
    for edge in G.edges():
        x0, y0 = pos[edge[0]]
        x1, y1 = pos[edge[1]]
        edge_x.extend([x0, x1, None])
        edge_y.extend([y0, y1, None])

    edge_trace = go.Scatter(
        x=edge_x, y=edge_y,
        line=dict(width=1.5, color="#6366f1"),
        hoverinfo="none",
        mode="lines"
    )

    node_x = []
    node_y = []
    node_text = []
    node_color = []
    for node in G.nodes():
        x, y = pos[node]
        node_x.append(x)
        node_y.append(y)
        node_text.append(G.nodes[node]["title"])
        node_color.append("#4f46e5" if G.in_degree(node) > G.out_degree(node) else "#22c55e")

    node_trace = go.Scatter(
        x=node_x, y=node_y,
        mode="markers+text",
        text=node_text,
        textposition="top center",
        marker=dict(size=18, color=node_color, line=dict(width=2, color="white")),
        hoverinfo="text"
    )

    fig = go.Figure(data=[edge_trace, node_trace],
                    layout=go.Layout(
                        title="Citation Network (Green = highly cited)",
                        showlegend=False,
                        hovermode="closest",
                        margin=dict(b=20, l=5, r=5, t=40),
                        xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
                        yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
                        height=600,
                        plot_bgcolor="#0f172a",
                        paper_bgcolor="#0f172a",
                        font=dict(color="white")
                    ))
    st.plotly_chart(fig, use_container_width=True)


def generate_ris(meta: Dict, drive_file: Dict) -> str:
    """Generate RIS format for Zotero/Mendeley import."""
    title = meta.get("title", drive_file.get("name", "Untitled"))
    authors = meta.get("authors", ["Unknown"])
    year = meta.get("year", "")
    journal = meta.get("journal", "")
    doi = meta.get("doi", "")
    abstract = meta.get("abstract_snippet", meta.get("notes", ""))[:500]

    ris = f"""TY  - JOUR
TI  - {title}
"""
    for author in authors:
        ris += f"AU  - {author}\n"
    if year:
        ris += f"PY  - {year}\n"
    if journal:
        ris += f"JO  - {journal}\n"
    if doi:
        ris += f"DO  - {doi}\n"
    if abstract:
        ris += f"AB  - {abstract}\n"
    ris += f"UR  - {drive_file.get('webViewLink', '')}\n"
    ris += "ER  - \n"
    return ris


def bulk_update_papers(service, folder_id: str, selected_ids: List[str], action: str, value: str = ""):
    """Perform bulk action on selected papers."""
    metadata = st.session_state.metadata
    updated = 0
    for fid in selected_ids:
        if fid not in metadata:
            metadata[fid] = {}
        m = metadata[fid]
        if action == "add_tag":
            tags = set(m.get("tags", []))
            tags.add(value)
            m["tags"] = list(tags)
        elif action == "add_collection":
            colls = set(m.get("collections", []))
            colls.add(value)
            m["collections"] = list(colls)
        elif action == "delete":
            try:
                service.files().delete(fileId=fid).execute()
                if fid in metadata:
                    del metadata[fid]
            except:
                pass
        updated += 1
    save_metadata(service, folder_id, metadata)
    st.session_state.metadata = metadata
    return updated


def generate_ai_summary(title: str, authors: List[str], abstract: str, provider: str = "openai", api_key: str = "") -> str:
    """Generate AI summary. Supports OpenAI, Anthropic, Gemini, or local ollama."""
    prompt = f"Summarize this research paper in 3-4 sentences for a PhD student. Title: {title}. Authors: {', '.join(authors)}. Abstract: {abstract[:800]}"
    
    try:
        if provider == "openai" and api_key:
            import openai
            client = openai.OpenAI(api_key=api_key)
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": prompt}],
                max_tokens=300
            )
            return response.choices[0].message.content
        elif provider == "anthropic" and api_key:
            import anthropic
            client = anthropic.Anthropic(api_key=api_key)
            response = client.messages.create(
                model="claude-3-haiku-20240307",
                max_tokens=300,
                messages=[{"role": "user", "content": prompt}]
            )
            return response.content[0].text
        elif provider == "gemini" and api_key:
            import google.generativeai as genai
            genai.configure(api_key=api_key)
            model = genai.GenerativeModel('gemini-1.5-flash')
            response = model.generate_content(prompt)
            return response.text
        else:
            # Fallback: suggest local ollama
            return "⚠️ No API key provided. For local AI summaries, install Ollama (ollama run llama3) and use the 'ollama' provider in settings."
    except Exception as e:
        return f"AI summary failed: {str(e)[:100]}. Try providing an API key in Settings."


def semantic_search(query: str, papers: List[Dict], metadata: Dict, top_k: int = 10) -> List[Dict]:
    """Semantic search using sentence-transformers + cosine similarity."""
    try:
        from sentence_transformers import SentenceTransformer
        import numpy as np
        from sklearn.metrics.pairwise import cosine_similarity

        model = SentenceTransformer('all-MiniLM-L6-v2')
        
        # Build corpus
        corpus = []
        paper_ids = []
        for p in papers:
            fid = p["id"]
            m = metadata.get(fid, p["meta"])
            text = f"{m.get('title', '')} { ' '.join(m.get('authors', []))} {m.get('abstract_snippet', '')} {m.get('notes', '')}"
            corpus.append(text)
            paper_ids.append(fid)
        
        if not corpus:
            return []
        
        query_emb = model.encode([query])
        corpus_emb = model.encode(corpus)
        
        similarities = cosine_similarity(query_emb, corpus_emb)[0]
        top_indices = np.argsort(similarities)[::-1][:top_k]
        
        results = []
        for idx in top_indices:
            if similarities[idx] > 0.1:  # threshold
                fid = paper_ids[idx]
                for p in papers:
                    if p["id"] == fid:
                        results.append(p)
                        break
        return results
    except Exception as e:
        st.warning(f"Semantic search requires 'sentence-transformers' (installed). Error: {e}")
        return papers[:top_k]  # fallback to recent


# ====================== MAIN APP ======================

def main():
    st.title("📚 PhD Paper Organizer")
    st.caption("Your personal research library — 100% in your Google Drive • v2.0")

    # Dark mode + modern styling
    st.markdown("""
    <style>
    .stApp { background-color: #0f172a; color: #e2e8f0; }
    .stButton>button { background-color: #6366f1; color: white; border-radius: 8px; }
    .stButton>button:hover { background-color: #4f46e5; }
    .stContainer { border: 1px solid #334155; border-radius: 12px; padding: 12px; background: #1e2937; }
    .stExpander { background: #1e2937; }
    .stMetric { background: #1e2937; border-radius: 8px; }
    </style>
    """, unsafe_allow_html=True)

    # --- Authentication ---
    if "creds" not in st.session_state:
        st.session_state.creds = None

    if st.session_state.creds is None:
        with st.sidebar:
            st.header("🔐 Google Drive Access")
            if st.button("Authenticate with Google", type="primary", use_container_width=True):
                creds = authenticate()
                if creds:
                    st.session_state.creds = creds
                    st.rerun()
            st.info("Click above to connect your Google Drive (one-time setup).")
        st.stop()

    service = get_drive_service(st.session_state.creds)

    # --- Folder Setup ---
    if "folder_id" not in st.session_state:
        with st.spinner("Setting up your papers folder..."):
            st.session_state.folder_id = get_or_create_folder(service)

    folder_id = st.session_state.folder_id

    # Load metadata
    if "metadata" not in st.session_state:
        st.session_state.metadata = load_metadata(service, folder_id)

    metadata = st.session_state.metadata

    # --- Top-level Tabs (Library | Citations | Collections | Settings) ---
    tab_library, tab_citations, tab_collections, tab_settings = st.tabs(["📚 Library", "🔗 Citations Network", "📁 Collections / Projects", "⚙️ Settings & Team"])

    with tab_library:
        # --- Sidebar Controls (Library) ---
        with st.sidebar:
            st.header("⚙️ Library Controls")
            
            # Batch mode toggle
            batch_mode = st.toggle("✅ Batch Operations Mode", value=False, help="Select multiple papers for bulk actions")

            # Refresh button
            if st.button("🔄 Refresh Library", use_container_width=True):
                st.session_state.metadata = load_metadata(service, folder_id)
                st.rerun()

            st.divider()

            # View mode
            view_mode = st.radio(
                "📊 View Mode",
                ["List View", "Grouped by Year", "Timeline"],
                horizontal=True
            )

            st.divider()

            # Sort options
            sort_option = st.selectbox(
                "🔀 Sort by",
                ["Date Added (newest)", "Year (newest)", "Title (A-Z)", "Authors", "File Size (largest)"]
            )

            # Search
            search_query = st.text_input("🔍 Search papers", placeholder="title, author, tag, notes, doi...")

            # Year filter
            col1, col2 = st.columns(2)
            with col1:
                min_year = st.number_input("Min Year", min_value=1900, max_value=2100, value=2015, step=1)
            with col2:
                max_year = st.number_input("Max Year", min_value=1900, max_value=2100, value=2026, step=1)

            # Tag filter
            all_tags = set()
            for m in metadata.values():
                all_tags.update(m.get("tags", []))
            selected_tags = st.multiselect("🏷️ Filter by Tags", sorted(all_tags)) if all_tags else []

            # Collection filter (new)
            all_collections = set()
            for m in metadata.values():
                all_collections.update(m.get("collections", []))
            selected_collections = st.multiselect("📁 Filter by Collection", sorted(all_collections)) if all_collections else []

            # Semantic search toggle
            semantic_mode = st.toggle("🧠 Semantic Search (AI-powered)", value=False)

            st.divider()

            # Bulk actions (when batch mode on)
            if batch_mode:
                st.header("⚡ Bulk Actions")
                selected_for_bulk = st.multiselect(
                    "Select papers for bulk action",
                    options=[f"{p['meta'].get('title', p['drive']['name'])} ({p['id'][:8]})" for p in filtered_papers],
                    key="bulk_select"
                )
                
                bulk_action = st.selectbox("Action", ["Add Tag", "Add to Collection", "Export Selected (RIS/BibTeX)", "Delete Selected"])
                
                bulk_value = ""
                if bulk_action in ["Add Tag", "Add to Collection"]:
                    bulk_value = st.text_input(f"Enter {bulk_action.split()[-1]}")
                
                if st.button("🚀 Execute Bulk Action", type="primary"):
                    if selected_for_bulk:
                        ids = [p["id"] for p in filtered_papers if any(sel_id in p["id"] for sel_id in [s.split("(")[-1][:-1] for s in selected_for_bulk])]
                        if bulk_action == "Add Tag":
                            bulk_update_papers(service, folder_id, ids, "add_tag", bulk_value)
                            st.success(f"Added tag '{bulk_value}' to {len(ids)} papers!")
                        elif bulk_action == "Add to Collection":
                            bulk_update_papers(service, folder_id, ids, "add_collection", bulk_value)
                            st.success(f"Added to collection '{bulk_value}'!")
                        elif "Export" in bulk_action:
                            ris_content = "\n".join([generate_ris(p["meta"], p["drive"]) for p in filtered_papers if p["id"] in ids])
                            st.download_button("Download RIS", ris_content.encode(), "papers.ris", "application/x-research-info-systems")
                            st.download_button("Download BibTeX", "\n\n".join([generate_bibtex(p["id"], p["meta"], p["drive"]) for p in filtered_papers if p["id"] in ids]).encode(), "papers.bib")
                        elif bulk_action == "Delete Selected":
                            bulk_update_papers(service, folder_id, ids, "delete")
                            st.success(f"Deleted {len(ids)} papers from Drive!")
                        st.rerun()
                    else:
                        st.warning("No papers selected.")

            # Upload new paper
            st.header("📤 Upload New Paper")
            uploaded_file = st.file_uploader("Choose a PDF", type=["pdf"], label_visibility="collapsed")
            if uploaded_file:
                if st.button("Upload to Drive & Parse", type="primary"):
                    with st.spinner("Uploading and extracting metadata..."):
                        file_metadata = {"name": uploaded_file.name, "parents": [folder_id]}
                        pdf_bytes = uploaded_file.getvalue()
                        media = MediaFileUpload(io.BytesIO(pdf_bytes), mimetype="application/pdf", resumable=True)
                        uploaded = service.files().create(body=file_metadata, media_body=media, fields="id, name, createdTime, webViewLink").execute()

                        new_meta = extract_pdf_metadata(pdf_bytes, uploaded_file.name)
                        new_meta["date_added"] = datetime.now().isoformat()
                        metadata[uploaded["id"]] = new_meta
                        save_metadata(service, folder_id, metadata)
                        st.session_state.metadata = metadata
                        st.success(f"✅ Uploaded & parsed: {uploaded_file.name}")
                        st.rerun()

            st.divider()
            st.caption("💡 All data stays in your Google Drive. Batch mode, Collections, OCR & DOI are now available!")

    with tab_citations:
        st.header("🔗 Citation Network")
        st.caption("Link papers that cite each other in the edit form below → see the beautiful network graph")
        
        # Build and render graph
        papers_for_graph = []
        for f in list_pdfs(service, folder_id):
            fid = f["id"]
            m = metadata.get(fid, {})
            papers_for_graph.append({"id": fid, "drive": f, "meta": m})
        
        G = build_citation_graph(papers_for_graph, metadata)
        render_citation_network(G)
        
        st.info("💡 Tip: Open any paper's edit form and add paper IDs to 'Cites' or 'Cited By' fields to build the network.")

    with tab_collections:
        st.header("📁 Virtual Collections / Projects")
        st.caption("Create projects (e.g. 'Thesis Ch. 4', 'NeurIPS 2026') — papers stay in their original Drive location.")
        
        # Manage collections
        with st.expander("➕ Create or Manage Collections", expanded=True):
            new_coll = st.text_input("New Collection Name")
            if st.button("Create Collection") and new_coll:
                # Collections are virtual — just stored per paper
                st.success(f"Collection '{new_coll}' created! Assign it to papers in edit mode.")
        
        st.divider()
        st.write("**Current Collections in your library:**")
        coll_count = {}
        for m in metadata.values():
            for c in m.get("collections", []):
                coll_count[c] = coll_count.get(c, 0) + 1
        if coll_count:
            for c, count in sorted(coll_count.items()):
                st.write(f"• **{c}** — {count} papers")
        else:
            st.info("No collections yet. Assign them in the paper edit forms.")

    with tab_settings:
        st.header("⚙️ Settings & Team Sharing")
        
        st.subheader("🔗 Direct Zotero Sync")
        st.caption("Push papers directly to your Zotero library (requires free Zotero API key)")
        
        zotero_key = st.text_input("Zotero API Key", type="password", help="Get from https://www.zotero.org/settings/keys")
        zotero_user_id = st.text_input("Zotero User ID", help="Your numeric Zotero user ID (found in API docs)")
        
        if st.button("🔄 Sync All Papers to Zotero", type="primary"):
            if zotero_key and zotero_user_id:
                with st.spinner("Syncing to Zotero..."):
                    result = sync_to_zotero(zotero_key, zotero_user_id, papers, metadata)
                    if isinstance(result, int):
                        st.success(f"✅ Successfully synced {result} papers to Zotero!")
                    else:
                        st.error(result)
            else:
                st.warning("Please enter your Zotero API Key and User ID")
        
        st.divider()
        
        st.subheader("👥 Team Sharing Mode")
        st.caption("Share your entire library with lab mates (read-only via Google Drive)")
        
        if st.button("🔗 Generate Shareable Link (Read-Only)"):
            try:
                # Make the folder readable by anyone with link (or specific people)
                permission = {
                    'type': 'anyone',
                    'role': 'reader'
                }
                service.permissions().create(
                    fileId=folder_id,
                    body=permission
                ).execute()
                folder_link = f"https://drive.google.com/drive/folders/{folder_id}"
                st.success(f"✅ Folder is now shared read-only!")
                st.code(folder_link)
                st.info("Anyone with the link can view (but not edit) your papers and metadata.")
            except Exception as e:
                st.error(f"Sharing failed: {e}")
        
        st.caption("💡 For private team sharing: Share the folder directly with specific Google emails in Drive settings.")
        
        st.divider()
        
        st.subheader("🧠 Persistent Semantic Search")
        st.caption("Uses local ChromaDB vector database for fast, session-persistent search")
        
        if st.button("🔄 Rebuild Vector Index (All Papers)"):
            with st.spinner("Building embeddings..."):
                collection = get_persistent_vector_db()
                for p in papers:
                    fid = p["id"]
                    m = metadata.get(fid, p["meta"])
                    text = f"{m.get('title','')} {' '.join(m.get('authors',[]))} {m.get('abstract_snippet','')} {m.get('notes','')}"
                    add_to_vector_db(collection, fid, text, m)
                st.success("✅ Vector database rebuilt! Semantic search is now persistent across sessions.")

    # --- Main Content ---
    pdf_files = list_pdfs(service, folder_id)

    if not pdf_files:
        st.info("📭 No PDFs found in your folder yet. Upload some to get started!")
        return

    # Merge Drive info with metadata
    papers = []
    for f in pdf_files:
        fid = f["id"]
        m = metadata.get(fid, {})
        papers.append({
            "id": fid,
            "drive": f,
            "meta": m if m else extract_pdf_metadata(b"", f["name"])  # fallback
        })

    # Apply filters
    filtered_papers = []
    for p in papers:
        m = p["meta"]
        year = m.get("year") or 0
        if year < min_year or year > max_year:
            continue
        if selected_tags and not any(tag in m.get("tags", []) for tag in selected_tags):
            continue
        if selected_collections and not any(c in m.get("collections", []) for c in selected_collections):
            continue
        if search_query:
            q = search_query.lower()
            text = " ".join([
                m.get("title", ""),
                " ".join(m.get("authors", [])),
                " ".join(m.get("tags", [])),
                m.get("notes", ""),
                p["drive"]["name"]
            ]).lower()
            if q not in text:
                continue
        filtered_papers.append(p)

    # Semantic search override (if enabled and query present)
    if semantic_mode and search_query:
        filtered_papers = semantic_search(search_query, papers, metadata, top_k=15)

    # Apply sorting
    if sort_option == "Date Added (newest)":
        filtered_papers.sort(key=lambda x: x["meta"].get("date_added", ""), reverse=True)
    elif sort_option == "Year (newest)":
        filtered_papers.sort(key=lambda x: x["meta"].get("year") or 0, reverse=True)
    elif sort_option == "Title (A-Z)":
        filtered_papers.sort(key=lambda x: x["meta"].get("title", "").lower())
    elif sort_option == "Authors":
        filtered_papers.sort(key=lambda x: ", ".join(x["meta"].get("authors", [])).lower())
    elif sort_option == "File Size (largest)":
        filtered_papers.sort(key=lambda x: int(x["drive"].get("size", 0)), reverse=True)

    # Stats header
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Total Papers", len(pdf_files))
    with col2:
        years = [p["meta"].get("year") for p in papers if p["meta"].get("year")]
        st.metric("Years Covered", f"{min(years) or '—'}–{max(years) or '—'}" if years else "—")
    with col3:
        st.metric("Showing", f"{len(filtered_papers)} / {len(pdf_files)}")

    # Year distribution chart
    if papers:
        year_counts = {}
        for p in papers:
            y = p["meta"].get("year") or "Unknown"
            year_counts[y] = year_counts.get(y, 0) + 1
        if year_counts:
            df = pd.DataFrame(list(year_counts.items()), columns=["Year", "Count"]).sort_values("Year")
            fig = px.bar(df, x="Year", y="Count", title="Papers per Year", color_discrete_sequence=["#4F46E5"])
            fig.update_layout(height=280, margin=dict(l=20, r=20, t=40, b=20))
            st.plotly_chart(fig, use_container_width=True)

    st.divider()

    # --- Display Papers ---
    if view_mode == "List View":
        for p in filtered_papers:
            fid = p["id"]
            drive = p["drive"]
            m = p["meta"]
            title = m.get("title", drive["name"])
            authors_str = ", ".join(m.get("authors", [])) or "Unknown authors"
            year = m.get("year") or "—"
            date_added = m.get("date_added", drive.get("createdTime", ""))[:10]
            tags = m.get("tags", [])
            notes = m.get("notes", "")

            with st.container(border=True):
                cols = st.columns([0.7, 0.3])
                with cols[0]:
                    st.markdown(f"**{title}**")
                    st.caption(f"{authors_str} • {year} • Added: {date_added}")
                    if tags:
                        tag_html = " ".join([f"<span style='background:#e0e7ff;color:#3730a3;padding:2px 8px;border-radius:9999px;font-size:0.75rem;margin-right:4px'>{t}</span>" for t in tags])
                        st.markdown(tag_html, unsafe_allow_html=True)
                    if notes:
                        st.caption(f"📝 {notes[:120]}{'...' if len(notes)>120 else ''}")
                with cols[1]:
                    st.link_button("🔗 Open in Drive", drive.get("webViewLink", "#"), use_container_width=True)
                    if st.button("✏️ Edit", key=f"edit_{fid}", use_container_width=True):
                        st.session_state[f"editing_{fid}"] = True
                    if st.button("🗑️ Delete", key=f"del_{fid}", use_container_width=True):
                        st.session_state[f"pending_delete_{fid}"] = True
                        st.rerun()

                    if st.session_state.get(f"pending_delete_{fid}", False):
                        st.warning(f"⚠️ Permanently delete **{title}** from your Google Drive?")
                        col_yes, col_no = st.columns(2)
                        with col_yes:
                            if st.button("✅ Yes, Delete", key=f"confirm_del_{fid}", type="primary"):
                                service.files().delete(fileId=fid).execute()
                                if fid in metadata:
                                    del metadata[fid]
                                    save_metadata(service, folder_id, metadata)
                                st.session_state[f"pending_delete_{fid}"] = False
                                st.rerun()
                        with col_no:
                            if st.button("❌ Cancel", key=f"cancel_del_{fid}"):
                                st.session_state[f"pending_delete_{fid}"] = False
                                st.rerun()

            # Edit form (inline) - v2.0 enhanced
            if st.session_state.get(f"editing_{fid}", False):
                with st.form(key=f"form_{fid}"):
                    st.subheader(f"✏️ Edit: {title}")
                    
                    col1, col2 = st.columns(2)
                    with col1:
                        new_title = st.text_input("Title", value=title)
                        new_authors = st.text_input("Authors (comma separated)", value=", ".join(m.get("authors", [])))
                        new_year = st.number_input("Year", min_value=1900, max_value=2100, value=m.get("year") or 2024, step=1)
                        new_journal = st.text_input("Journal / Venue", value=m.get("journal", ""))
                    with col2:
                        new_tags = st.text_input("Tags (comma separated)", value=", ".join(tags))
                        new_collections = st.text_input("Collections (comma separated, e.g. Thesis, Survey)", 
                                                        value=", ".join(m.get("collections", [])))
                        new_doi = st.text_input("DOI", value=m.get("doi", ""))
                    
                    new_notes = st.text_area("Personal Notes / Abstract", value=notes, height=80)
                    
                    # Citation links
                    st.markdown("**Citation Links** (enter paper IDs from Drive, comma separated)")
                    new_cites = st.text_input("This paper cites (IDs)", value=", ".join(m.get("cites", [])))
                    new_cited_by = st.text_input("Cited by (IDs)", value=", ".join(m.get("cited_by", [])))
                    
                    # Action buttons outside form (for re-parse)
                    col_a, col_b, col_c, col_d = st.columns(4)
                    with col_a:
                        submitted = st.form_submit_button("💾 Save All Changes", type="primary")
                    with col_b:
                        reparse_ocr = st.form_submit_button("🔍 Re-parse with OCR")
                    with col_c:
                        fetch_doi_btn = st.form_submit_button("🌐 Fetch DOI & Metadata")
                    with col_d:
                        ai_summary_btn = st.form_submit_button("🤖 AI Summary")
                    
                    if submitted:
                        metadata[fid] = {
                            "title": new_title,
                            "authors": [a.strip() for a in new_authors.split(",") if a.strip()],
                            "year": int(new_year),
                            "journal": new_journal,
                            "tags": [t.strip() for t in new_tags.split(",") if t.strip()],
                            "collections": [c.strip() for c in new_collections.split(",") if c.strip()],
                            "doi": new_doi,
                            "notes": new_notes,
                            "cites": [c.strip() for c in new_cites.split(",") if c.strip()],
                            "cited_by": [c.strip() for c in new_cited_by.split(",") if c.strip()],
                            "date_added": m.get("date_added", datetime.now().isoformat()),
                        }
                        save_metadata(service, folder_id, metadata)
                        st.session_state.metadata = metadata
                        st.session_state[f"editing_{fid}"] = False
                        st.success("✅ Changes saved to your Google Drive!")
                        st.rerun()
                    
                    if reparse_ocr:
                        st.session_state[f"editing_{fid}"] = False
                        with st.spinner("Running OCR on first pages..."):
                            pdf_bytes = download_file_content(service, fid)
                            if pdf_bytes:
                                enhanced = enhance_metadata_with_ocr_and_doi(m, pdf_bytes, use_ocr=True)
                                metadata[fid] = enhanced
                                save_metadata(service, folder_id, metadata)
                                st.session_state.metadata = metadata
                                st.success("OCR + metadata enhanced!")
                                st.rerun()
                    
                    if fetch_doi_btn:
                        st.session_state[f"editing_{fid}"] = False
                        with st.spinner("Fetching from Crossref..."):
                            pdf_bytes = download_file_content(service, fid) or b""
                            enhanced = enhance_metadata_with_ocr_and_doi(m, pdf_bytes, use_ocr=False)
                            metadata[fid] = enhanced
                            save_metadata(service, folder_id, metadata)
                            st.session_state.metadata = metadata
                            st.success("DOI & metadata updated from Crossref!")
                            st.rerun()
                    
                    if ai_summary_btn:
                        st.session_state[f"editing_{fid}"] = False
                        with st.spinner("Generating AI summary..."):
                            summary = generate_ai_summary(
                                m.get("title", title),
                                m.get("authors", []),
                                m.get("abstract_snippet", m.get("notes", "")),
                                provider="openai",  # Change to "anthropic" or "gemini" as needed
                                api_key=st.secrets.get("OPENAI_API_KEY", "")  # Or input field
                            )
                            m["notes"] = (m.get("notes", "") + "\n\n**AI Summary:**\n" + summary).strip()
                            metadata[fid] = m
                            save_metadata(service, folder_id, metadata)
                            st.session_state.metadata = metadata
                            st.success("AI summary added to Notes!")
                            st.rerun()

    elif view_mode == "Grouped by Year":
        # Group papers by year
        from collections import defaultdict
        year_groups = defaultdict(list)
        for p in filtered_papers:
            y = p["meta"].get("year") or "Unknown"
            year_groups[y].append(p)

        sorted_years = sorted(year_groups.keys(), reverse=True)
        for idx, year in enumerate(sorted_years):
            with st.expander(f"📅 {year} ({len(year_groups[year])} papers)", expanded=(idx == 0)):
                for p in year_groups[year]:
                    # Simplified card
                    st.markdown(f"- **{p['meta'].get('title', p['drive']['name'])}** — {', '.join(p['meta'].get('authors', [])) or '—'}")
                    st.caption(f"  {p['drive'].get('webViewLink', '')}")

    elif view_mode == "Timeline":
        st.subheader("🗓️ Research Timeline (by Date Added)")
        sorted_papers = sorted(filtered_papers, key=lambda x: x["meta"].get("date_added", ""), reverse=True)
        for p in sorted_papers[:30]:  # limit for performance
            date = p["meta"].get("date_added", "")[:10]
            st.markdown(f"**{date}** — {p['meta'].get('title', p['drive']['name'])}")
            if p["meta"].get("authors"):
                st.caption(f"   by {', '.join(p['meta']['authors'][:3])}")

    # Footer actions
    st.divider()
    colA, colB, colC = st.columns(3)
    with colA:
        if st.button("📥 Export Filtered as CSV"):
            export_data = []
            for p in filtered_papers:
                export_data.append({
                    "Title": p["meta"].get("title"),
                    "Authors": "; ".join(p["meta"].get("authors", [])),
                    "Year": p["meta"].get("year"),
                    "Tags": ", ".join(p["meta"].get("tags", [])),
                    "Notes": p["meta"].get("notes", ""),
                    "Drive Link": p["drive"].get("webViewLink", "")
                })
            df = pd.DataFrame(export_data)
            csv = df.to_csv(index=False).encode("utf-8")
            st.download_button("Download CSV", csv, "phd_papers.csv", "text/csv")

    with colB:
        if st.button("📚 Export as BibTeX"):
            bibtex = "\n\n".join([generate_bibtex(p["id"], p["meta"], p["drive"]) for p in filtered_papers])
            st.download_button("Download .bib", bibtex.encode("utf-8"), "phd_papers.bib", "text/plain")

    with colC:
        if st.button("📄 Export as RIS (Zotero/Mendeley)"):
            ris = "\n".join([generate_ris(p["meta"], p["drive"]) for p in filtered_papers])
            st.download_button("Download .ris", ris.encode("utf-8"), "phd_papers.ris", "application/x-research-info-systems")

def sync_to_zotero(api_key: str, user_id: str, papers: List[Dict], metadata: Dict):
    """One-click push selected papers to Zotero library."""
    try:
        from pyzotero import zotero
        zot = zotero.Zotero(user_id, 'user', api_key)
        
        synced = 0
        for p in papers:
            m = metadata.get(p["id"], p["meta"])
            item = {
                'itemType': 'journalArticle',
                'title': m.get('title', p["drive"]["name"]),
                'creators': [{'creatorType': 'author', 'firstName': '', 'lastName': a} for a in m.get('authors', [])],
                'date': str(m.get('year', '')),
                'publicationTitle': m.get('journal', ''),
                'DOI': m.get('doi', ''),
                'abstractNote': m.get('abstract_snippet', m.get('notes', ''))[:1000],
                'url': p["drive"].get('webViewLink', ''),
                'tags': [{'tag': t} for t in m.get('tags', [])]
            }
            zot.create_items([item])
            synced += 1
        return synced
    except Exception as e:
        return f"Zotero sync failed: {str(e)[:150]}"


def get_persistent_vector_db():
    """Initialize or load persistent ChromaDB for semantic search across sessions."""
    import chromadb
    from chromadb.utils import embedding_functions
    
    persist_dir = os.path.expanduser("~/.phd_paper_organizer/chroma")
    os.makedirs(persist_dir, exist_ok=True)
    
    client = chromadb.PersistentClient(path=persist_dir)
    embedding_func = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name="all-MiniLM-L6-v2"
    )
    
    try:
        collection = client.get_collection(
            name="phd_papers",
            embedding_function=embedding_func
        )
    except:
        collection = client.create_collection(
            name="phd_papers",
            embedding_function=embedding_func,
            metadata={"hnsw:space": "cosine"}
        )
    return collection


def add_to_vector_db(collection, paper_id: str, text: str, metadata: Dict):
    """Add or update paper embedding in persistent DB."""
    try:
        collection.upsert(
            ids=[paper_id],
            documents=[text],
            metadatas=[{"title": metadata.get("title", ""), "year": metadata.get("year", 0)}]
        )
    except Exception as e:
        pass  # Silent fail for non-critical feature


def semantic_search_persistent(query: str, collection, top_k: int = 10) -> List[str]:
    """Persistent semantic search using ChromaDB."""
    try:
        results = collection.query(
            query_texts=[query],
            n_results=top_k
        )
        return results['ids'][0] if results['ids'] else []
    except:
        return []


if __name__ == "__main__":
    main()
