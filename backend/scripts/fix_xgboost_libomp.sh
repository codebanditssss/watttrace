#!/bin/bash
# XGBoost's macOS wheel expects Homebrew's libomp. Without Homebrew, point it at the copy scikit-learn bundles.
set -e
cd "$(dirname "$0")/.."
SP=$(.venv/bin/python -c "import sysconfig; print(sysconfig.get_paths()['purelib'])")
LIB="$SP/xgboost/lib/libxgboost.dylib"
if otool -l "$LIB" | grep -q "@loader_path/../../sklearn/.dylibs"; then
  echo "rpath already present"
else
  install_name_tool -add_rpath "@loader_path/../../sklearn/.dylibs" "$LIB"
  codesign --force --sign - "$LIB"
fi
.venv/bin/python -c "import xgboost, shap; print('xgboost', xgboost.__version__, 'shap', shap.__version__)"
