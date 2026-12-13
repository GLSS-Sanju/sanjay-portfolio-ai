# Sanjay G. L. — Developer Portfolio & AI Portfolio Assistant

A full-stack developer portfolio for **Sanjay G. L.** — Full-Stack Developer, Python Developer, and AI Workflow Engineer, pursuing a Bachelor of Computer Applications (BCA · 3rd Year, 5th Semester, 2024–2027) based in **Shivamogga (Shimoga), Karnataka, India**.

Powered by a hardened Python Flask backend, a gzip-compressed auto-updating AI agent dataset, **117 projects**, **86 certifications**, **3 internships/traineeships**, cookie consent logging, and a hidden password-protected Admin Console.

- **Live Portfolio:** [https://sanjaygl.vercel.app/](https://sanjaygl.vercel.app/)
- **Live Project Hub:** [https://sanjay-project-hub.vercel.app/](https://sanjay-project-hub.vercel.app/)
- **GitHub:** [@SanjayGL-8123](https://github.com/SanjayGL-8123) · [@sanjayGL2006](https://github.com/sanjayGL2006)
- **LinkedIn:** [linkedin.com/in/sanjaygl3006](https://www.linkedin.com/in/sanjaygl3006)

---

## Highlights

- **117 Projects** across AI & ML (`29`), Web Apps (`45`), Tools & Security (`31`), Games (`7`), and Portfolios & Profiles (`5`).
- **86 Certifications** including OpenAI Academy, Microsoft (AZ-900, Copilot, GenAI & Agents, Responsible AI), IBM SkillsBuild, Tech Mahindra Foundation, Cursa, Great Learning, Cisco Networking Academy, HackerRank, NPTEL, DeepLearning.AI, Coding Ninjas, and C-DAC / ISEA.
- **3 Internships / Traineeships:**
  1. **Milano Infotech** — AI, ML & Python Developer Intern (`Aug 2026 – Present`)
  2. **Abeyaantrix Engineering Solutions** — Graduate Trainee, Python with AI and ML (`06/08/2026 – 10/10/2026`)
  3. **Oasis Infobyte (AICTE OIB-SIP)** — Web Development & Designing Intern, Star Performer (`05/02/2026 – 15/03/2026`, ID: `OIB/F1/IP353`)
- **Compressed Auto-Updating AI Dataset (`agent_dataset/`):** Compiles live JSON/TXT sources into `agent_dataset/sanjay_dataset.json.gz` (~30.9 KB, **74.7% compressed**, **220 Q&A pairs**). Automatically rebuilds locally when any source file hash changes.
- **WebP-Only Visual Assets:** All raster assets in `frontend/assets/` use `.webp` format, including the `1200×630` Open Graph preview card (`og-preview.webp`).
- **Security Hardening:** Debug mode off by default, strict CORS with `Vary: Origin`, HSTS & security headers (in both Flask and `vercel.json`), spoof-resistant IP rate limiting, input sanitization & length caps, CRLF header protection, Fernet encryption for contact messages, `MAX_CONTENT_LENGTH` (1 MB), hashed admin auth, and constant-time API/webhook signature helpers.
- **Privacy-Respecting Cookie Consent & Hidden Admin Console:** Visitors can accept or decline optional cookies. IP address & cookie metadata are stored **only** on explicit **Accept**. A hidden admin dashboard (no public button) shows chat history, repeated-question stats, and consented logs.

---

## Project Structure

Only `README.md`, `sitemap.xml`, `vercel.json`, and `.gitignore` live at the project root:

```text
portfolio-with-agent/
├── .gitignore
├── README.md
├── sitemap.xml                 # Updated SEO sitemap
├── vercel.json                 # Vercel Python routing & security headers
├── frontend/                   # All frontend files
│   ├── index.html              # Main single-page portfolio
│   ├── projects.html           # 117-project catalog with filters & search
│   ├── privacy.html            # Privacy policy page
│   ├── admin.html              # Hidden password-protected admin dashboard
│   ├── manifest.json           # PWA manifest
│   ├── robots.txt              # Crawler rules
│   ├── sw.js                   # Service worker
│   ├── css/                    # Stylesheets
│   ├── js/                     # Client logic, AI chat, projectsData.js, cookieConsent.js
│   └── assets/                 # WebP-only images, images.json, Resume (PDF & DOCX)
├── backend/                    # All backend files
│   ├── app.py                  # Flask API server, security middleware & AI agent engine
│   ├── api/index.py            # Vercel serverless WSGI entry point
│   ├── requirements.txt        # Python dependencies (Python 3.13+ compatible)
│   ├── .python-version
│   ├── .env                    # Local secrets (gitignored — never commit)
│   └── .env.example            # Example environment variables
├── docker/                     # Docker configuration
│   ├── Dockerfile
│   ├── docker-compose.yml
│   └── .dockerignore
├── database/                   # SQLite database
│   └── portfolio.db
├── data/                       # Canonical JSON sources
│   ├── identity.json
│   ├── projects.json
│   ├── knowledge.json
│   └── sanjay_ai_dataset.json
├── agent_dataset/              # Compressed AI agent dataset
│   ├── build_dataset.py        # Auto-builder & SHA-256 freshness checker
│   ├── sanjay_dataset.json.gz  # Gzip-compressed unified knowledge (~30.9 KB)
│   └── dataset_manifest.json   # Source hashes, counts & compression metrics
├── sanjay-ai-agent/            # Modular agent profile & system prompt
│   ├── education.json
│   ├── personal_profile.json
│   ├── projects.json
│   ├── skills.json
│   └── system_prompt.txt
└── k8s/                        # Kubernetes manifests
```

---

## Running Locally (Windows PowerShell)

```powershell
cd portfolio-with-agent
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
python backend\app.py
```

Open **`http://127.0.0.1:5000/`** in your browser.

### Rebuild Compressed Agent Dataset (optional)

`backend/app.py` rebuilds the dataset automatically when source files change locally. To run it manually:

```powershell
python agent_dataset\build_dataset.py
```

---

## Environment Variables (`backend/.env` & Vercel)

Never commit real secrets to Git. Set these in `backend/.env` locally and in **Vercel Project Settings → Environment Variables**:

```env
ENCRYPTION_KEY=<fernet_key>
ADMIN_USERNAME=<your_admin_username>
ADMIN_PASSWORD_HASH=<werkzeug_scrypt_hash>
# Optional:
# ALLOWED_ORIGINS=https://your-custom-domain.com
# DATABASE_URL=mysql+pymysql://user:password@host:3306/db
```

Generate a password hash:

```powershell
python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('YOUR_PASSWORD'))"
```

Generate a Fernet encryption key:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

---

## Docker

```powershell
docker compose -f docker\docker-compose.yml up --build
```

---

## Deployment (Vercel)

1. Ensure `ENCRYPTION_KEY`, `ADMIN_USERNAME`, and `ADMIN_PASSWORD_HASH` are configured in Vercel Environment Variables.
2. Push changes to your GitHub `main` branch.
3. Vercel builds from `backend/api/index.py` using `vercel.json` and deploys to **[https://sanjaygl.vercel.app](https://sanjaygl.vercel.app)**.

---

<p align="center">
  <sub>Designed &amp; Engineered by Sanjay G. L. · Built with Flask, Modern Web Standards &amp; AI.</sub>
</p>
