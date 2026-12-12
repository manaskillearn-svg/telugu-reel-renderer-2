# Telugu Reel Renderer

A small FastAPI service for rendering Telugu narration over portrait business visuals, burning Telugu subtitles, and uploading the MP4 to Cloudinary.

## Deploy on Railway

1. Create a GitHub repository named `telugu-reel-renderer`.
2. Add these files at the repository root: `Dockerfile`, `requirements.txt`, `app.py`, `.dockerignore`.
3. In Railway, add a new service from that GitHub repository.
4. Railway detects the root `Dockerfile`. Generate a public domain in Settings > Networking.
5. Add the environment variables listed below and deploy.

## Required Railway variables

- `RENDER_API_KEY`: long random secret. The n8n HTTP Request must send `Authorization: Bearer <same secret>`.
- `PEXELS_API_KEY`: Pexels API key.
- `CLOUDINARY_CLOUD_NAME`: Cloudinary cloud name.
- `CLOUDINARY_API_KEY`: Cloudinary API key.
- `CLOUDINARY_API_SECRET`: Cloudinary API secret.

Optional:
- `TTS_VOICE=te-IN-ShrutiNeural` (female) or `te-IN-MohanNeural` (male)
- `MAX_SCRIPT_CHARS=3500`

## Test

GET `https://YOUR-RAILWAY-DOMAIN/health`

POST `https://YOUR-RAILWAY-DOMAIN/render` with header:
`Authorization: Bearer YOUR_RENDER_API_KEY`

JSON body:
```json
{
  "script_telugu": "మీ చిన్న వ్యాపారాన్ని ఆన్‌లైన్‌లో అభివృద్ధి చేయాలనుకుంటున్నారా? ప్రతిరోజూ కస్టమర్లకు ఉపయోగపడే కంటెంట్‌ను పంచుకోండి.",
  "visual_keywords": ["small business owner", "marketing", "entrepreneur"],
  "voice_style": "Telugu neural",
  "format": "9:16",
  "duration": 30,
  "subtitles": true
}
```

The response contains `video_url`, a public HTTPS MP4 URL suitable for Meta's Reel publishing endpoint.

## Notes

- This renderer uses Pexels stock photos, not generative AI video.
- Edge TTS is an online service; availability and terms can change. Do not treat it as a guaranteed commercial SLA.
- Subtitle timing is aligned to individual generated narration clips. It is not word-level karaoke highlighting.
- Railway usage is not guaranteed to be free. Monitor service CPU, memory, and deployment usage.
- Test the generated Telugu font rendering and voice quality before enabling automatic daily publishing.
