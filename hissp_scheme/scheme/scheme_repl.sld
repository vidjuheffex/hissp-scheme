(define-library (scheme repl)
  (export interaction-environment)
  (import (only hissp_scheme.runtime.load_runtime interaction-environment)))
