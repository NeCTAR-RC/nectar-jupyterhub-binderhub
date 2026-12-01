FROM quay.io/jupyterhub/k8s-hub:4.3.5

USER root

# oslo.messaging for notebook usage notifications (Ceilometer/Gnocchi)
# sentry-sdk for error reporting (Sentry/GlitchTip)
ARG PIP_CACHE_DIR=/tmp/pip-cache
COPY requirements.txt /tmp/requirements.txt
RUN --mount=type=cache,target=${PIP_CACHE_DIR} \
    pip install -r /tmp/requirements.txt

USER 1000

# Add Nectar theme
COPY --chown=1000 ./theme /usr/local/etc/jupyterhub/theme/

# Fail the build when the theme's copy of JupyterHub's head scripts no
# longer matches the base image (see check_head_scripts.py)
RUN --mount=type=bind,source=check_head_scripts.py,target=/tmp/check_head_scripts.py \
    python3 /tmp/check_head_scripts.py

# Add Nectar theme config
COPY --chown=1000 jupyterhub_config_theme.py /usr/local/etc/jupyterhub/jupyterhub_config.d/

# Add notebook usage telemetry
COPY --chown=1000 nectar_notebook_telemetry.py /usr/local/etc/jupyterhub/
COPY --chown=1000 jupyterhub_config_telemetry.py /usr/local/etc/jupyterhub/jupyterhub_config.d/

# Add Sentry/GlitchTip error reporting
COPY --chown=1000 jupyterhub_config_sentry.py /usr/local/etc/jupyterhub/jupyterhub_config.d/
