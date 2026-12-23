# GrabVid muxing backend (prepared, not deployed)

Own implementation of the ytdown-style flow observed publicly at
app.ytdown.to/en38 (2026-12-23): paste link, format list, press download,
server joins picture+sound with a progress bar, finished file kept a few
hours, MP4 with sound up to 1080p. No code copied, their backend is not
used as a dependency.

## Why this cannot live on Vercel
Muxing needs yt-dlp + ffmpeg, minutes of CPU and temp storage. Vercel
serverless functions time out and cannot hold/serve merged files. That is
why GrabVid today lists adaptive (video-only) + audio separately above
360p, and only 360p muxed comes ready-made from YouTube.

## Free host evaluation (checked 2026-12-23)
- Render free web service: $0, Docker, 512 MB RAM, 0.1 CPU, sleeps after
  15 min idle (~1 min wake), 750 instance-hours/month, 5 GB bandwidth.
  Viable for low volume; bandwidth is the binding limit for video.
  Needs swed's Render account (GitHub sign-in), no card for free tier.
- Hugging Face Spaces Docker: CPU Basic hardware is free but creating a
  Docker Space now requires PRO ($9/mo). Not free. Rejected.
- Railway/Fly.io: no meaningful free tier without card/trial credit.
  Rejected under no-pay rule.
- Self-hosted cobalt on Render: same host limits, heavier than this
  minimal yt-dlp service, and cobalt's YouTube support also bot-checks.
  This service is simpler and merges to MP4 like the reference.

Honest limit: a datacenter IP (Render too) can still be bot-checked by
YouTube for some videos. yt-dlp's client rotation + this job flow raises
success rate and gives true merged HD, it does not guarantee 100%.

## Deploy steps (need swed, ~5 min, no payment)
1. render.com, sign up with GitHub, New Web Service, Docker, point at a
   repo containing this folder, Free instance.
2. Give gadha the service URL (https://<name>.onrender.com).
3. gadha wires GrabVid frontend: merged MP4 button per height calls
   POST /jobs, polls progress, downloads file. Vercel chain stays as
   instant fallback.
