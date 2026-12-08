(define-library (web repl)
  (export install-python-package install-scheme-package available-scheme-packages
          scheme-package-libraries)
  (import (only browser_console install-python-package install-scheme-package
                               available-scheme-packages scheme-package-libraries)))
