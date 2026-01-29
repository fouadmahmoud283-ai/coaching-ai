# Backend Deployment Guide

## Deploy to Render.com (Free Tier)

### Prerequisites
- GitHub account
- Render.com account (sign up at https://render.com)

### Step-by-Step Deployment

#### 1. Push your code to GitHub
```bash
# If you haven't already, initialize git in the backend folder
cd backend
git init
git add .
git commit -m "Initial commit for deployment"

# Create a new repository on GitHub and push
git remote add origin YOUR_GITHUB_REPO_URL
git push -u origin main
```

#### 2. Deploy on Render

1. **Sign up/Login** to [Render.com](https://render.com)

2. **Create New Web Service**
   - Click "New +" → "Web Service"
   - Connect your GitHub repository
   - Select your `online-coaching` repository

3. **Configure Service**
   - **Name**: `online-coaching-backend` (or your preferred name)
   - **Region**: Choose closest to your users
   - **Branch**: `main`
   - **Root Directory**: `backend`
   - **Environment**: `Docker`
   - **Plan**: `Free`

4. **Environment Variables**
   Add these in the "Environment" section:
   - `GEMINI_API_KEY`: `AIzaSyDQISD1Yj68cUjbxwPG6uoKR_Sm6H6-Fo4`
   - `MODEL_NAME`: `models/gemini-2.5-flash`
   - `FRONTEND_ORIGIN`: `*` (or your frontend URL)
   - `USE_GEMINI`: `true`
   - `PORT`: `8000`

5. **Deploy**
   - Click "Create Web Service"
   - Wait for deployment (5-10 minutes)

#### 3. Access Your API

Once deployed, your backend will be available at:
```
https://online-coaching-backend.onrender.com
```

Test your endpoints:
- Health check: `https://your-app.onrender.com/v1/health`
- API docs: `https://your-app.onrender.com/docs`

#### 4. Update Frontend

Update your frontend `.env` to point to the new backend URL:
```
VITE_API_URL=https://your-app.onrender.com
```

### Important Notes

⚠️ **Free Tier Limitations:**
- Service spins down after 15 minutes of inactivity
- First request after sleep takes 30-60 seconds (cold start)
- 750 hours/month of runtime (enough for continuous use)

⚠️ **Security:**
- Never commit `.env` files with API keys to GitHub
- Use Render's environment variables for secrets
- Consider restricting `FRONTEND_ORIGIN` to your actual frontend URL

### Alternative Free Deployment Options

1. **Railway.app** - 500 hours/month free
2. **Fly.io** - Generous free tier
3. **Google Cloud Run** - Free tier with usage limits
4. **Vercel** - For serverless functions (requires code restructuring)

### Troubleshooting

**Build fails:**
- Check Render build logs
- Ensure all dependencies are in `requirements.txt` or `pyproject.toml`

**API not responding:**
- Verify environment variables are set correctly
- Check Render logs for errors
- Ensure PORT is set to 8000

**CORS errors:**
- Set `FRONTEND_ORIGIN` to your frontend URL
- Or use `*` for development (not recommended for production)

### Monitoring

- View logs in Render dashboard
- Set up health check endpoint monitoring
- Consider upgrading to paid tier for better performance
