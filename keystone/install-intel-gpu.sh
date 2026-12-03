#!/bin/sh
# Adds Intel iGPU acceleration to the image, on amd64 only: OpenVINO for ONNX Runtime has
# no ARM build, and ARM boards have no Intel GPU. Keystone uses OpenVINO when it is
# installed and falls back to the CPU by itself if the GPU can't be used.
set -eu

ARCH="$(dpkg --print-architecture)"
if [ "$ARCH" != "amd64" ]; then
    echo "Intel GPU support skipped on $ARCH."
    exit 0
fi

# ONNX Runtime with the OpenVINO execution provider. The wheel bundles OpenVINO 2025.4 and
# replaces the CPU-only onnxruntime (both install the same Python module).
ORT_OPENVINO_VERSION=1.24.1

# Intel's last OpenCL driver for Gen8-Gen11 iGPUs (Broadwell to Ice Lake: most 6th-10th gen
# Core chips, and Celeron/Pentium J and N up to Jasper Lake). Debian 13 packages only the
# driver for Gen12 and newer. Checksums: the driver's is from Intel's release notes; Intel
# publishes none for the compiler, so these were computed from the release downloads.
NEO_LEGACY=24.35.30872.36
IGC_LEGACY=1.0.17537.24
NEO_URL="https://github.com/intel/compute-runtime/releases/download/${NEO_LEGACY}"
IGC_URL="https://github.com/intel/intel-graphics-compiler/releases/download/igc-${IGC_LEGACY}"

pip uninstall -y onnxruntime
pip install --no-cache-dir "onnxruntime-openvino==${ORT_OPENVINO_VERSION}"

# OpenCL for OpenVINO's GPU plugin, and VA-API for decoding AI Port camera video
# (iHD for Broadwell and newer, i965 for older chips).
apt-get update
apt-get install -y --no-install-recommends \
    intel-opencl-icd ocl-icd-libopencl1 intel-media-va-driver i965-va-driver

mkdir -p /tmp/neo
cd /tmp/neo
python3 - "$IGC_URL" "$IGC_LEGACY" "$NEO_URL" "$NEO_LEGACY" <<'EOF'
import hashlib
import sys
import urllib.request

igc_url, igc, neo_url, neo = sys.argv[1:5]
files = {
    f"{igc_url}/intel-igc-core_{igc}_amd64.deb":
        "c1e1ecdfe2064c047c552651cfdcdafc504f2033afafba65654338b880048b67",
    f"{igc_url}/intel-igc-opencl_{igc}_amd64.deb":
        "dd016400f87fa2b6a9fa9fbcca7eb4a2629174a29de679709f9bec5cede88b0e",
    f"{neo_url}/intel-opencl-icd-legacy1_{neo}_amd64.deb":
        "bbe71e4f414259e06a10cde72c29a2bd78d41b2bb2f6f8463b1806797fe66e85",
}
for url, expected in files.items():
    name = url.rsplit("/", 1)[1]
    with urllib.request.urlopen(url, timeout=600) as response:
        data = response.read()
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected:
        sys.exit(f"Checksum mismatch for {name}: expected {expected}, got {actual}")
    with open(name, "wb") as out:
        out.write(data)
    print(f"Downloaded {name}")
EOF

# The legacy driver sits beside Debian's (its own library and ICD file, compiler in
# /usr/local/lib), and the OpenCL loader gives each GPU to the driver that supports it.
apt-get install -y --no-install-recommends ./*.deb
ldconfig

cd /
rm -rf /tmp/neo /var/lib/apt/lists/*
