# Gemma 3 4B Instruct (GGUF, Q4_K_M) served by the llama.cpp HTTP server.
#
# The model is downloaded at build time from a public (non-gated) Hugging Face
# repo, so no Hugging Face token is needed, and its SHA-256 is verified.
# The resulting image (~3.5 GB) is self-contained: the pod needs no volume.
#
# Build (Jenkins does this):  docker build --platform linux/amd64 -f docker/Dockerfile -t <image> docker/

FROM ghcr.io/ggml-org/llama.cpp:server-v1.1.1

ARG MODEL_REPO=ggml-org/gemma-3-4b-it-GGUF
ARG MODEL_FILE=gemma-3-4b-it-Q4_K_M.gguf
ARG MODEL_SHA256=882e8d2db44dc554fb0ea5077cb7e4bc49e7342a1f0da57901c0802ea21a0863

RUN mkdir -p /models \
 && curl --fail --location --silent --show-error --retry 5 --retry-delay 10 \
         -o "/models/${MODEL_FILE}" \
         "https://huggingface.co/${MODEL_REPO}/resolve/main/${MODEL_FILE}" \
 && echo "${MODEL_SHA256}  /models/${MODEL_FILE}" | sha256sum -c - \
 && chmod 0444 "/models/${MODEL_FILE}"

ENV LLAMA_ARG_HOST=0.0.0.0 \
    LLAMA_ARG_PORT=8080

EXPOSE 8080

# Defaults for running the image on its own. In Kubernetes these are
# overridden by `args:` in k8s/gemma3-summarizer.yaml (tune there, no rebuild).
# The API key is NOT baked in: it comes from the LLAMA_API_KEY env variable.
CMD ["--model", "/models/gemma-3-4b-it-Q4_K_M.gguf", \
     "--alias", "gemma-3-4b-it", \
     "--ctx-size", "8192", \
     "--parallel", "1", \
     "--threads", "4", \
     "--n-predict", "1024", \
     "--jinja"]
