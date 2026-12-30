# For more information, please refer to https://aka.ms/vscode-docker-python
FROM python:3-slim

EXPOSE 8000

# Keeps Python from generating .pyc files in the container
ENV PYTHONDONTWRITEBYTECODE=1

# Turns off buffering for easier container logging
ENV PYTHONUNBUFFERED=1

# Install pip requirements
COPY requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir -r requirements.txt

WORKDIR /app
# Copy only the source directories needed at runtime to avoid bringing
# along tooling artifacts or secrets.
COPY tutorial /app/tutorial
COPY VERSION ./VERSION

RUN python tutorial/manage.py collectstatic --noinput

# Creates a non-root user with an explicit UID. It only owns the data folders; the code stays root's.
# /app/tutorial is writable for the log files the app creates there. The sticky bit (1775) keeps
# the user from renaming or deleting the code.
RUN useradd -u 5678 -m appuser \
    && mkdir -p /data /app/tutorial/user_databases \
    && chown -R appuser:appuser /data /app/tutorial/user_databases \
    && chgrp appuser /app/tutorial \
    && chmod 1775 /app/tutorial

COPY docker/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

USER appuser

# Set working directory to the Django project directory
WORKDIR /app/tutorial

ENTRYPOINT ["/entrypoint.sh"]
# During debugging, this entry point will be overridden. For more information, please refer to https://aka.ms/vscode-docker-python-debug
ARG BUILD_VERSION=
ENV BUILD_VERSION=$BUILD_VERSION

CMD ["gunicorn", "--bind", "0.0.0.0:8000", "tutorial.wsgi"]
