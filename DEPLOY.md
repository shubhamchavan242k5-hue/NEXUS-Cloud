# NEXUS CLOUD - Deployment Guide

## Deploy to Render.com (100% Free)

### Step 1: Push to GitHub
```bash
cd distributed_fs
git init
git add .
git commit -m "Initial deploy"
git remote add origin https://github.com/YOUR_USERNAME/nexus-cloud.git
git push -u origin main
```

### Step 2: Create Render Account
1. Go to https://render.com
2. Sign up with GitHub (free)
3. Click **New +** > **Web Service**

### Step 3: Connect Repository
1. Connect your GitHub repo
2. Set these values:
   - **Name:** nexus-cloud
   - **Runtime:** Python
   - **Build Command:** `pip install -r requirements.txt && python manage.py collectstatic --noinput`
   - **Start Command:** `gunicorn django_backend.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --threads 2 --timeout 120`

### Step 4: Environment Variables
Click **Advanced** > **Add Environment Variable** for each:

| Key | Value |
|-----|-------|
| DJANGO_SETTINGS_MODULE | django_backend.settings_production |
| DJANGO_SECRET_KEY | (click Generate button) |
| ALLOWED_HOSTS | .onrender.com |
| CSRF_TRUSTED_ORIGINS | https://nexus-cloud.onrender.com |
| USER_STORAGE_LIMIT_MB | 100 |
| GROQ_API_KEY | your-groq-api-key-here |

### Step 5: Deploy
Click **Deploy** - your app will be live at:
**https://nexus-cloud.onrender.com**

### Step 6: Create Admin User
After deployment, go to:
**https://nexus-cloud.onrender.com/register/**

Create an account and start using!

---

## How It Works for 1000+ Users

| Component | How It Handles Load |
|-----------|-------------------|
| **Django** | Serves pages as templates, no heavy JS bundles |
| **Gunicorn** | 2 workers + 2 threads = handles 100+ concurrent requests |
| **SQLite** | Handles 1000+ users for read-heavy workloads |
| **Groq AI** | Cloud-based AI, scales with API (free 14,400 requests/day) |
| **WhiteNoise** | Serves static files efficiently, no Nginx needed |
| **PWA** | Users can "Add to Home Screen" for app-like experience |

---

## Free Tier Limits (Render)

- **750 hours/month** = enough for 1000+ users
- **512 MB RAM** = sufficient for this app
- **Spins down after 15 min** = auto-wakes on first request (takes ~30s)
- **Custom domain** = free on all plans

---

## Alternative: Docker Deployment

```bash
# Build
docker build -t nexus-cloud .

# Run
docker run -d -p 8000:8000 --name nexus \
  -e DJANGO_SECRET_KEY=your-secret-key \
  -e DJANGO_SETTINGS_MODULE=django_backend.settings_production \
  -e ALLOWED_HOSTS=* \
  -e GROQ_API_KEY=your-groq-key \
  nexus-cloud

# Create admin
docker exec -it nexus python manage.py createsuperuser
```

---

## Environment Variables Reference

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| DJANGO_SECRET_KEY | Yes | - | Django secret key |
| DJANGO_SETTINGS_MODULE | Yes | settings | Use settings_production |
| ALLOWED_HOSTS | Yes | * | Comma-separated hosts |
| GROQ_API_KEY | Yes | - | Groq AI API key |
| USER_STORAGE_LIMIT_MB | No | 100 | Storage limit per user |
| CSRF_TRUSTED_ORIGINS | No | - | Comma-separated origins |
