#!/usr/bin/env python3
"""One-click deployment helper for NEXUS CLOUD."""
import subprocess
import sys
import os

def run(cmd, check=True):
    print(f"  > {cmd}")
    result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if result.returncode != 0 and check:
        print(f"  ERROR: {result.stderr}")
        sys.exit(1)
    return result.stdout

print("=" * 50)
print("  NEXUS CLOUD - Deployment Helper")
print("=" * 50)

# Step 1: Verify files
print("
[1/5] Verifying deployment files...")
required = ['Dockerfile', 'Procfile', 'render.yaml', 'requirements.txt', 'manage.py']
for f in required:
    if not os.path.exists(f):
        print(f"  MISSING: {f}")
        sys.exit(1)
print("  All files present!")

# Step 2: Test production settings
print("
[2/5] Testing production settings...")
os.environ['DJANGO_SETTINGS_MODULE'] = 'django_backend.settings_production'
run(f"{sys.executable} -c "import django; django.setup(); print('  Django OK')"")

# Step 3: Collect static files
print("
[3/5] Collecting static files...")
run(f"{sys.executable} manage.py collectstatic --noinput")

# Step 4: Run migrations
print("
[4/5] Running migrations...")
run(f"{sys.executable} manage.py migrate --noinput")

# Step 5: Create superuser (if needed)
print("
[5/5] Setup complete!")
print("
" + "=" * 50)
print("  DEPLOYMENT READY!")
print("=" * 50)
print("
To deploy to Render.com (FREE):
")
print("  1. Create a GitHub repo:")
print("     git remote add origin https://github.com/YOUR_USER/nexus-cloud.git")
print("     git push -u origin master")
print("
  2. Go to https://render.com")
print("     - Click 'New +' > 'Web Service'")
print("     - Connect your GitHub repo")
print("     - Set environment variables:")
print("       DJANGO_SETTINGS_MODULE = django_backend.settings_production")
print("       DJANGO_SECRET_KEY = (click Generate)")
print("       ALLOWED_HOSTS = .onrender.com")
print("     - Click 'Deploy'")
print("
  3. Your app will be live at:")
print("     https://your-app-name.onrender.com")
print("
  That's it! Free hosting for 1000+ users!")
