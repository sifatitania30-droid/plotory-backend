# Plotory Backend

**Plotory** adalah aplikasi pendamping penulisan cerita berbasis AI yang membantu penulis mengembangkan cerita, mengelola naskah, serta menjaga konsistensi alur, karakter, dan dunia cerita melalui AI Agent.

Repository ini berisi kode sumber backend Plotory berupa REST API yang menghubungkan aplikasi frontend, database, dan layanan AI.

## 1. Key Features

- **AI Writing Assistant:** Membantu penulis mengembangkan ide dan konsep cerita.
- **AI Agent:** Menjalankan tugas analisis cerita menggunakan tools yang terhubung dengan backend.
- **Story Continuity Analysis:** Menganalisis konsistensi cerita, karakter, dan aturan dunia.
- **Chapter Management:** Mengelola proyek dan bab cerita, termasuk versioning, compare, dan rollback.
- **Human-in-the-Loop:** Pengguna dapat meninjau dan menyetujui atau menolak tindakan AI sebelum perubahan tertentu dilakukan.
- **Conversation Management:** Menyimpan dan mengelola percakapan AI per project.
- **Story Management:** Mengelola story bible, karakter beserta foto, relasi karakter, lokasi beserta foto, plot outline, story events, cover project, export, dan audit log.

## 2. Tech Stack

| Komponen | Teknologi |
|---|---|
| Backend Framework | Python, FastAPI |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Data Validation | Pydantic |
| AI Primary Provider | Google Gemini |
| AI Fallback Provider | Groq |
| Authentication | JWT |
| Password Hashing | bcrypt |
| Deployment | Railway |
| Containerization | Docker |

## 3. System Prerequisites

- Python 3.12
- PostgreSQL 16
- Git
- Docker dan Docker Compose (opsional)
- Google Gemini API Key
- Groq API Key (opsional, untuk fallback)

## 4. Environment Variables

Buat file `.env` di root project. File ini tidak boleh diunggah ke repository publik.

| Variable | Keterangan |
|---|---|
| `DATABASE_URL` | URL koneksi database PostgreSQL |
| `JWT_SECRET` | Secret untuk autentikasi JWT |
| `GEMINI_API_KEY` | API Key Google Gemini |
| `GROQ_API_KEY` | API Key Groq untuk fallback (opsional) |
| `GEMINI_MODEL` | Model Gemini (default: `gemini-3.5-flash-lite`) |
| `GROQ_MODEL` | Model Groq (default: `openai/gpt-oss-120b`) |
| `JWT_EXPIRE_MINUTES` | Masa berlaku JWT (default: `1440`) |
| `AGENT_MAX_STEPS` | Batas langkah AI Agent (default: `8`) |
| `APPROVAL_TTL_HOURS` | Masa berlaku persetujuan (default: `24`) |
| `EXPORT_DIR` | Direktori penyimpanan hasil export (default: `exports`) |
| `UPLOAD_DIR` | Direktori penyimpanan file upload (default: `uploads`) |
| `MAX_UPLOAD_BYTES` | Batas ukuran file upload dalam byte (default: `5242880`) |

Gunakan file `.env.example` sebagai referensi konfigurasi apabila tersedia.

## 5. Getting Started

### A. Clone Repository

```bash
git clone https://github.com/sifatitania30-droid/plotory-backend.git
cd plotory-backend
```

### B. Menjalankan PostgreSQL

Jika menggunakan Docker Compose:

```bash
docker compose up -d db
```

Pastikan konfigurasi port database sesuai dengan `docker-compose.yml`.

### C. Create Virtual Environment

```bash
python3.12 -m venv .venv
```

Aktifkan virtual environment:

macOS/Linux:

```bash
source .venv/bin/activate
```

### D. Install Dependencies

```bash
pip install -r requirements.txt
```

### E. Configure Environment

Buat file `.env` di root project dan isi konfigurasi sesuai bagian Environment Variables.

Pastikan `DATABASE_URL` mengarah ke database PostgreSQL yang sedang berjalan.

### F. Run Backend

```bash
uvicorn app.main:app --reload
```

Backend dapat diakses melalui:

```text
http://127.0.0.1:8000
```

Dokumentasi API:

```text
http://127.0.0.1:8000/docs
```

## 6. Usage Example

Setelah backend berjalan, pengguna dapat berinteraksi melalui aplikasi frontend atau dokumentasi Swagger.

Contoh alur penggunaan:

1. Pengguna melakukan autentikasi melalui API.
2. Pengguna membuat atau memilih proyek cerita.
3. Pengguna mengelola bab, karakter, lokasi, plot, dan story bible.
4. Pengguna memberikan instruksi kepada AI Agent.
5. AI Agent menjalankan analisis atau tindakan menggunakan tools backend.
6. Jika tindakan memerlukan persetujuan, pengguna dapat meninjau dan menyetujui atau menolak tindakan tersebut.
7. Hasil analisis atau tindakan dikembalikan kepada pengguna.

Contoh pemeriksaan status backend:

```http
GET /health
```

## 7. Demo Credentials

Untuk membuat data demo pada lingkungan lokal, jalankan:

```bash
python seed.py
```

Akun demo lokal:

- Email: `demo@plotory.app`
- Password: `Demo12345!`

**Catatan:** Kredensial tersebut digunakan untuk data demo lokal hasil proses seed. Akses akun demo pada deployment perlu dikonfigurasi dan diuji secara terpisah.

## 8. Deployment

Backend Plotory:

https://plotory-backend-production.up.railway.app

Dokumentasi API:

https://plotory-backend-production.up.railway.app/docs

## 9. License & Acknowledgments

Plotory dikembangkan oleh Tim Azta untuk kompetisi Tech League 2026 – GDGoC IPB University.

Terima kasih kepada:

- Google, untuk layanan Gemini API.
- Groq, untuk layanan AI fallback.
- Para pengembang dan komunitas open-source atas library dan tools yang digunakan dalam proyek ini.

Hak cipta kode sumber dimiliki oleh tim pengembang. Penggunaan dan distribusi kode mengikuti ketentuan yang ditetapkan oleh tim pengembang.
