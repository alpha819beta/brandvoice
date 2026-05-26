One of the systems in flight is an internal content-production engine. It pulls short-form vertical video, regenerates the first frame through a brand-identity-preserving image-generation provider chain, then drives a motion-video provider against the original clip.

Stack is Next.js, Postgres, R2, Apify, WaveSpeed, ffmpeg, worker queue, full audit trail. The interesting part isn't any one piece. It's the orchestration: which provider failed, what fallback was used, where the intermediate assets live, what the final cost was per piece.

Most teams stop at "the LLM works". We start there. The next thirty hours are the part nobody writes about — the queue retries, the drift detection, the eval suite that runs every prompt change, the dashboard that tells the operator at a glance whether last night's batch was healthy.

This isn't the only system on the queue. Recruitment scoring is on it. Performance reporting is on it. Internal QA is on it. The build queue reshuffles week to week based on what's bottlenecking us.
