# NEXUS CLOUD - Deployment Guide

## Free Hosting for 1000 Users

### Option 1: Render.com (Recommended - 100% Free)

**Steps:**
1. Push your code to GitHub
2. Go to https://render.com and sign up (free)
3. Click "New +" > "Web Service"
4. Connect your GitHub repo
5. Set these environment variables:
   - DJANGO_SETTINGS_MODULE = django_backend.settings_production
   - DJANGO_SECRET_KEY = (click Generate)
   - ALLOWED_HOSTS = .onrender.com
   - USER_STORAGE_LIMIT_MB = 100
6. Click "Deploy"

**Your app will be live at:** https://your-app-name.onrender.com

**Free Tier Limits:**
- 750 hours/month (enough for 1000 users)
- 512 MB RAM
- Spins down after 15 min inactivity (auto-wakes on request)

---

### Option 2: Docker (Self-Host on Any VPS)

**Steps:**
1. Install Docker on your server
2. Build the image:
   docker build -t nexus-cloud .
3. Run the container:
   docker run -d -p 8000:8000 --name nexus nexus-cloud

**Your app will be live at:** http://your-server-ip:8000

---

### Option 3: Railway ( Free Credit/Month)

1. Go to https://railway.app
2. Connect GitHub repo
3. Set same environment variables as Render
4. Deploy

---

## After Deployment

1. Create admin user:
   docker exec -it nexus python manage.py createsuperuser
   (or use the register page on the web)

2. Default login:
   - Username: admin
   - Password: admin123

3. Upload files and share with anyone!

---

## Scaling to 1000 Users

The app is designed for 1000+ concurrent users:
- SQLite handles 1000+ users easily for read-heavy workloads
- Gunicorn with 4 workers handles concurrent requests
- WhiteNoise serves static files efficiently
- File deduplication saves storage space
- View-only share links prevent abuse

**To scale further:**
- Upgrade to Render paid plan (/month) for more RAM
- Switch to PostgreSQL for better write performance
- Add Redis for caching
- Use CDN for static files

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| DJANGO_SECRET_KEY | (required) | Secret key for security |
| DJANGO_SETTINGS_MODULE | settings_production | Use production settings |
| ALLOWED_HOSTS | * | Comma-separated allowed hosts |
| USER_STORAGE_LIMIT_MB | 100 | Storage limit per user in MB |
