FROM python:3.13-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    openssh-client \
    curl \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Copy dependency specifications
COPY requirements.txt pyproject.toml ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source code
COPY src/ ./src/
RUN pip install --no-cache-dir -e .

# Expose port for SSE transport if used
EXPOSE 8000

ENV PYTHONUNBUFFERED=1

ENTRYPOINT ["mcp-vyos"]
CMD ["--transport", "stdio"]
