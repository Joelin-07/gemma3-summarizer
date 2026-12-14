# A small instruct model (GGUF) served by the llama.cpp HTTP server.
# Default: Gemma 3 4B Instruct Q4_0. Jenkins overrides the MODEL_* build args
# to build another model (see the MODELS list in the Jenkinsfile).
#
# The model is downloaded at build time from a public (non-gated) Hugging Face
# repo, pinned to an exact commit, and its SHA-256 is verified, so no Hugging
# Face token is needed and the file can never change silently.
# Q4_0 is used instead of Q4_K_M because llama.cpp has faster CPU kernels for
# it (weights are repacked at load time), which speeds up prompt processing.
# The resulting image (~3.4 GB) is self-contained: the pod needs no volume.
#
# Build (Jenkins does this):  docker build --platform linux/amd64 -f docker/Dockerfile -t <image> docker/

FROM ghcr.io/ggml-org/llama.cpp:server-v1.1.1

ARG MODEL_REPO=bartowski/google_gemma-3-4b-it-GGUF
ARG MODEL_REVISION=71506238f970075ca85125cd749c28b1b0eee84e
ARG MODEL_FILE=google_gemma-3-4b-it-Q4_0.gguf
ARG MODEL_SHA256=824eac1a66f41074afa1e4dc8834216505c32175878b44a929c50c1baf05720e

# Stored under a fixed name so the k8s args don't depend on which file is used.
RUN mkdir -p /models \
 && curl --fail --location --silent --show-error --retry 5 --retry-delay 10 \
         -o /models/model.gguf \
         "https://huggingface.co/${MODEL_REPO}/resolve/${MODEL_REVISION}/${MODEL_FILE}" \
 && echo "${MODEL_SHA256}  /models/model.gguf" | sha256sum -c - \
 && chmod 0444 /models/model.gguf \
 && echo "${MODEL_REPO}@${MODEL_REVISION}/${MODEL_FILE}" > /models/SOURCE

ENV LLAMA_ARG_HOST=0.0.0.0 \
    LLAMA_ARG_PORT=8080

EXPOSE 8080

# Defaults for running the image on its own. In Kubernetes these are
# overridden by `args:` in k8s/gemma3-summarizer.yaml (tune there).
# The API key is NOT baked in: it comes from the LLAMA_API_KEY env variable.
CMD ["--model", "/models/model.gguf", \
     "--alias", "gemma-3-4b-it", \
     "--ctx-size", "8192", \
     "--parallel", "1", \
     "--threads", "3", \
     "--threads-batch", "3", \
     "--flash-attn", "on", \
     "--n-predict", "1024", \
     "--jinja"]
