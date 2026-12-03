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
pip uninstall -y onnxruntime
pip install --no-cache-dir "onnxruntime-openvino==1.24.1"

# VA-API drivers for decoding AI Port camera video: iHD for Broadwell and newer, i965 for
# older chips. ocl-icd-libopencl1 is the OpenCL loader that OpenVINO's GPU plugin uses.
apt-get update
apt-get install -y --no-install-recommends \
    ocl-icd-libopencl1 intel-media-va-driver i965-va-driver

# Intel's OpenCL drivers, which Debian 13 doesn't package. Two are needed:
# - compute-runtime 26.44 (with graphics compiler 2.43) for Gen12 and newer iGPUs:
#   11th-gen Core, N100/N-series and later.
# - compute-runtime 24.35 legacy1 (with graphics compiler 1.0) for Gen8-Gen11: most
#   5th-10th gen Core chips, and Celeron/Pentium J and N up to Jasper Lake.
# They install side by side (separate libraries and ICD files), and the OpenCL loader gives
# each GPU to the driver that supports it. Checksums come from Intel's release notes and
# .sum files, except the legacy compiler's: Intel publishes none for it, so those were
# computed from the release downloads.
mkdir -p /tmp/neo
cd /tmp/neo
python3 - <<'EOF'
import hashlib
import sys
import urllib.request

NEO = "https://github.com/intel/compute-runtime/releases/download"
IGC = "https://github.com/intel/intel-graphics-compiler/releases/download"
FILES = {
    # Gen12 and newer
    f"{NEO}/26.44.40734.8/intel-opencl-icd_26.44.40734.8-0_amd64.deb":
        "9d54a23957cb695a9602d389e70d124b3734331a732e7e20074bb6894e221d22",
    f"{NEO}/26.44.40734.8/libigdgmm12_22.10.2_amd64.deb":
        "053fceadb84a1d2f9a30a0d1bc9b16424b3f1a90cc49900fcd80aadcf25c8a4d",
    f"{IGC}/v2.43.9/intel-igc-core-2_2.43.9+23453_amd64.deb":
        "552916f771d8ec69a04e88f7c5a760f29c9cb2302dbf721ebde2144eae94817f",
    f"{IGC}/v2.43.9/intel-igc-opencl-2_2.43.9+23453_amd64.deb":
        "aec09bf2e1f30f6bfb79597a42b3f7d9935c5835c5cfbf863f28ceff48fc88d6",
    # Gen8 to Gen11 (legacy1)
    f"{NEO}/24.35.30872.36/intel-opencl-icd-legacy1_24.35.30872.36_amd64.deb":
        "bbe71e4f414259e06a10cde72c29a2bd78d41b2bb2f6f8463b1806797fe66e85",
    f"{IGC}/igc-1.0.17537.24/intel-igc-core_1.0.17537.24_amd64.deb":
        "c1e1ecdfe2064c047c552651cfdcdafc504f2033afafba65654338b880048b67",
    f"{IGC}/igc-1.0.17537.24/intel-igc-opencl_1.0.17537.24_amd64.deb":
        "dd016400f87fa2b6a9fa9fbcca7eb4a2629174a29de679709f9bec5cede88b0e",
}
for url, expected in FILES.items():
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

apt-get install -y --no-install-recommends ./*.deb
ldconfig

cd /
rm -rf /tmp/neo /var/lib/apt/lists/*
