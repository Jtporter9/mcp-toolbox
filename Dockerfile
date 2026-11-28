FROM python:3.12-slim

# Deno lets yt-dlp solve YouTube's JavaScript challenges.
COPY --from=denoland/deno:bin-2.5.6 /deno /usr/local/bin/deno

RUN pip install --no-cache-dir "fastmcp==4.2.5" uvicorn httpx "yt-dlp[default,curl-cffi]" \
    && useradd -m -u 10010 app

WORKDIR /app
COPY server.py entrypoint.sh backends.json ./
RUN chmod +x entrypoint.sh
USER app
ENV PATH="/home/app/.local/bin:$PATH"
EXPOSE 8010
ENTRYPOINT ["./entrypoint.sh"]
