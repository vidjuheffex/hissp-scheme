(define-library (scheme process-context)
  (export command-line exit emergency-exit get-environment-variable get-environment-variables)
  (import (scheme base))
  (begin
    (define command-line hissp_scheme.runtime.system_interface..command_line)
    (define exit hissp_scheme.runtime.system_interface..exit_process)
    (define emergency-exit hissp_scheme.runtime.system_interface..emergency_exit)
    (define get-environment-variable hissp_scheme.runtime.system_interface..environment_variable)
    (define get-environment-variables hissp_scheme.runtime.system_interface..environment_variables)))
