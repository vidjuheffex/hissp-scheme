;; R7RS `(scheme base)`.
;;
;; The core syntax (`define`, `lambda`, `if`, `set!`, `begin`, the `let`
;; family, `do`, `case`, `quote`, `quasiquote`, and the syntax definition
;; forms) is the expander's own, in `ocotillo/lang/expand.py`. This
;; library imports it from `ocotillo.lang.core` and exports it with the
;; derived syntax and the procedures defined here.

(define-library (scheme base)
  (export
    +
    -
    *
    /
    =
    <
    >
    <=
    >=
    quote
    quasiquote
    unquote
    unquote-splicing
    else
    =>
    _
    ...
    define
    lambda
    begin
    if
    let
    let*
    letrec
    letrec*
    do
    set!
    define-syntax
    let-syntax
    letrec-syntax
    syntax-rules
    and
    or
    when
    unless
    cond
    case
    procedure?
    apply
    call-with-current-continuation
    call/cc
    dynamic-wind
    values
    call-with-values
    raise
    raise-continuable
    with-exception-handler
    guard
    error
    error-object?
    error-object-message
    error-object-irritants
    file-error?
    read-error?
    make-parameter
    parameterize
    define-record-type
    define-values
    let-values
    let*-values
    cond-expand
    include
    include-ci
    syntax-error
    not
    boolean?
    boolean=?
    number?
    complex?
    real?
    rational?
    integer?
    exact?
    inexact?
    exact-integer?
    zero?
    positive?
    negative?
    odd?
    even?
    max
    min
    abs
    quotient
    remainder
    modulo
    floor/
    floor-quotient
    floor-remainder
    truncate/
    truncate-quotient
    truncate-remainder
    gcd
    lcm
    numerator
    denominator
    floor
    ceiling
    truncate
    round
    exact
    inexact
    rationalize
    features
    square
    exact-integer-sqrt
    expt
    number->string
    string->number
    symbol?
    symbol->string
    string->symbol
    symbol=?
    list?
    make-list
    list-tail
    list-set!
    list-copy
    memq
    memv
    member
    assq
    assv
    assoc
    map
    for-each
    string?
    make-string
    string
    string-length
    string-ref
    string-set!
    string=?
    string<?
    string>?
    string<=?
    string>=?
    substring
    string-append
    string->list
    list->string
    string-copy
    string-copy!
    string-fill!
    string-map
    string-for-each
    char?
    char=?
    char<?
    char>?
    char<=?
    char>=?
    char->integer
    integer->char
    vector-map
    vector-for-each
    bytevector
    bytevector?
    make-bytevector
    bytevector-length
    bytevector-u8-ref
    bytevector-u8-set!
    bytevector-copy
    bytevector-copy!
    bytevector-append
    utf8->string
    string->utf8
    current-input-port
    current-output-port
    current-error-port
    input-port?
    output-port?
    textual-port?
    binary-port?
    port?
    input-port-open?
    output-port-open?
    close-port
    close-input-port
    close-output-port
    call-with-port
    open-input-string
    open-output-string
    get-output-string
    open-input-bytevector
    open-output-bytevector
    get-output-bytevector
    eof-object
    eof-object?
    read-char
    peek-char
    read-line
    read-string
    char-ready?
    read-u8
    peek-u8
    u8-ready?
    read-bytevector
    read-bytevector!
    newline
    write-char
    write-string
    write-u8
    write-bytevector
    flush-output-port
    cons
    list
    eq?
    eqv?
    equal?
    pair?
    null?
    car
    cdr
    list-ref
    length
    append
    reverse
    set-car!
    set-cdr!
    vector?
    make-vector
    vector
    vector-length
    vector-ref
    vector-set!
    vector->list
    list->vector
    vector->string
    string->vector
    vector-copy
    vector-copy!
    vector-append
    vector-fill!
    caar
    cadr
    cdar
    cddr)
  (import ocotillo.lang.core
          ocotillo.lang.dot_syntax
          ;; Calls of these compile to Python operators. They're imported
          ;; and not defined, because the compiler does that only for a
          ;; name that no Scheme code can assign, which a variable that a
          ;; library defines isn't.
          (rename (only ocotillo.runtime.arithmetic
                        add sub mul num_eq num_lt num_gt num_le num_ge)
                  (add +)
                  (sub -)
                  (mul *)
                  (num_eq =)
                  (num_lt <)
                  (num_gt >)
                  (num_le <=)
                  (num_ge >=))
          (rename (only ocotillo.runtime.pairs vector_ref vector_set_bang)
                  (vector_ref vector-ref)
                  (vector_set_bang vector-set!)))
  (begin
    (define-syntax and
      ;; R7RS `and`: short-circuit left to right and return the last true value.
      (syntax-rules ()
        ((and)
         #t)
        ((and test)
         test)
        ((and test rest ...)
         (if test
           (and rest ...)
           #f))))

    (define-syntax or
      ;; R7RS `or`: short-circuit left to right and return the first true value.
      (syntax-rules ()
        ((or)
         #f)
        ((or test)
         test)
        ((or test rest ...)
         (let ((value test))
           (if value
             value
             (or rest ...))))))

    (define-syntax when
      ;; R7RS `when`: run body only when the test is true.
      (syntax-rules ()
        ((when test body ...)
         (if test
           (begin body ...)
           #f))))

    (define-syntax unless
      ;; R7RS `unless`: run body only when the test is false.
      (syntax-rules ()
        ((unless test body ...)
         (if test
           #f
           (begin body ...)))))

    (define-syntax cond
      ;; R7RS `cond` subset with `else`, bare test clauses, normal body clauses,
      ;; and `=>` recipient clauses.
      (syntax-rules (else =>)
        ((cond)
         #f)
        ((cond (else result ...))
         (begin result ...))
        ((cond (test => recipient) clause ...)
         (let ((value test))
           (if value
             (recipient value)
             (cond clause ...))))
        ((cond (test) clause ...)
         (let ((value test))
           (if value
             value
             (cond clause ...))))
        ((cond (test result ...) clause ...)
         (if test
           (begin result ...)
           (cond clause ...)))))

    ;; ---------------------------------------------------------------------------
    ;; Control: continuations, multiple values, exceptions, parameters
    ;; ---------------------------------------------------------------------------
    ;; Implemented in `ocotillo/runtime/control_runtime.py`. `call/cc` is
    ;; escape-only: invoking a continuation after its `call/cc` returned raises
    ;; `ContinuationError`.

    (define procedure? ocotillo.runtime.control_runtime..procedure_q)
    (define apply ocotillo.runtime.control_runtime..apply)
    (define call-with-current-continuation ocotillo.runtime.control_runtime..call_cc)
    (define call/cc ocotillo.runtime.control_runtime..call_cc)
    (define dynamic-wind ocotillo.runtime.control_runtime..dynamic_wind)
    (define values ocotillo.runtime.control_runtime..values)
    (define call-with-values ocotillo.runtime.control_runtime..call_with_values)
    (define raise-continuable ocotillo.runtime.control_runtime..raise_continuable)
    (define with-exception-handler ocotillo.runtime.control_runtime..with_exception_handler)
    (define error ocotillo.runtime.control_runtime..error)
    (define error-object? ocotillo.runtime.control_runtime..error_object_q)
    (define error-object-message ocotillo.runtime.control_runtime..error_object_message)
    (define error-object-irritants ocotillo.runtime.control_runtime..error_object_irritants)
    (define file-error? ocotillo.runtime.control_runtime..file_error_q)
    (define read-error? ocotillo.runtime.control_runtime..read_error_q)
    (define make-parameter ocotillo.runtime.control_runtime..make_parameter)

    ;; ---------------------------------------------------------------------------
    ;; Booleans, equivalence, numbers, symbols, and lists
    ;; ---------------------------------------------------------------------------
    ;; Implemented in `ocotillo/runtime/base_runtime.py`.

    (define not ocotillo.runtime.booleans..not_)
    (define boolean? ocotillo.runtime.booleans..boolean_q)
    (define boolean=? ocotillo.runtime.booleans..boolean_eq_q)
    (define eq? ocotillo.runtime.base_runtime..eq_q)
    (define eqv? ocotillo.runtime.base_runtime..eqv_q)
    (define equal? ocotillo.runtime.base_runtime..equal_q)

    ;; `+`, `-`, `*`, `=`, `<`, `>`, `<=` and `>=` are imported above.
    (define / ocotillo.runtime.arithmetic..div)
    (define number? ocotillo.runtime.base_runtime..number_q)
    (define complex? ocotillo.runtime.base_runtime..complex_q)
    (define real? ocotillo.runtime.base_runtime..real_q)
    (define rational? ocotillo.runtime.base_runtime..rational_q)
    (define integer? ocotillo.runtime.base_runtime..integer_q)
    (define exact? ocotillo.runtime.base_runtime..exact_q)
    (define inexact? ocotillo.runtime.base_runtime..inexact_q)
    (define exact-integer? ocotillo.runtime.base_runtime..exact_integer_q)
    (define zero? ocotillo.runtime.base_runtime..zero_q)
    (define positive? ocotillo.runtime.base_runtime..positive_q)
    (define negative? ocotillo.runtime.base_runtime..negative_q)
    (define odd? ocotillo.runtime.base_runtime..odd_q)
    (define even? ocotillo.runtime.base_runtime..even_q)
    (define max ocotillo.runtime.base_runtime..max_)
    (define min ocotillo.runtime.base_runtime..min_)
    (define abs ocotillo.runtime.base_runtime..abs_)
    (define quotient ocotillo.runtime.base_runtime..truncate_quotient)
    (define remainder ocotillo.runtime.base_runtime..truncate_remainder)
    (define modulo ocotillo.runtime.base_runtime..floor_remainder)
    (define floor/ ocotillo.runtime.base_runtime..floor_slash)
    (define floor-quotient ocotillo.runtime.base_runtime..floor_quotient)
    (define floor-remainder ocotillo.runtime.base_runtime..floor_remainder)
    (define truncate/ ocotillo.runtime.base_runtime..truncate_slash)
    (define truncate-quotient ocotillo.runtime.base_runtime..truncate_quotient)
    (define truncate-remainder ocotillo.runtime.base_runtime..truncate_remainder)
    (define gcd ocotillo.runtime.base_runtime..gcd)
    (define lcm ocotillo.runtime.base_runtime..lcm)
    (define numerator ocotillo.runtime.base_runtime..numerator)
    (define denominator ocotillo.runtime.base_runtime..denominator)
    (define floor ocotillo.runtime.base_runtime..floor)
    (define ceiling ocotillo.runtime.base_runtime..ceiling)
    (define truncate ocotillo.runtime.base_runtime..truncate)
    (define round ocotillo.runtime.base_runtime..round_)
    (define exact ocotillo.runtime.numeric_syntax..exact)
    (define inexact ocotillo.runtime.base_runtime..inexact)
    (define rationalize ocotillo.runtime.base_runtime..rationalize)
    (define features ocotillo.runtime.features..features)
    (define square ocotillo.runtime.base_runtime..square)
    (define exact-integer-sqrt ocotillo.runtime.base_runtime..exact_integer_sqrt)
    (define expt ocotillo.runtime.base_runtime..expt)
    (define number->string ocotillo.runtime.base_runtime..number_to_string)
    (define string->number ocotillo.runtime.numeric_syntax..string_to_number)

    (define symbol? ocotillo.runtime.symbols..symbol_q)
    (define symbol->string ocotillo.runtime.symbols..symbol_to_string)
    (define string->symbol ocotillo.runtime.symbols..string_to_symbol)
    (define symbol=? ocotillo.runtime.symbols..symbol_eq_q)

    (define list? ocotillo.runtime.base_runtime..list_q)
    (define make-list ocotillo.runtime.base_runtime..make_list)
    (define list-tail ocotillo.runtime.base_runtime..list_tail)
    (define list-set! ocotillo.runtime.base_runtime..list_set_bang)
    (define list-copy ocotillo.runtime.base_runtime..list_copy)
    (define memq ocotillo.runtime.base_runtime..memq)
    (define memv ocotillo.runtime.base_runtime..memv)
    (define member ocotillo.runtime.base_runtime..member)
    (define assq ocotillo.runtime.base_runtime..assq)
    (define assv ocotillo.runtime.base_runtime..assv)
    (define assoc ocotillo.runtime.base_runtime..assoc)
    (define map ocotillo.runtime.base_runtime..map_)
    (define for-each ocotillo.runtime.base_runtime..for_each)
    (define vector-map ocotillo.runtime.base_runtime..vector_map)
    (define vector-for-each ocotillo.runtime.base_runtime..vector_for_each)

    ;; ---------------------------------------------------------------------------
    ;; Strings and characters
    ;; ---------------------------------------------------------------------------
    ;; Implemented in `ocotillo/runtime/string_runtime.py`.

    (define string? ocotillo.runtime.string_runtime..string_q)
    (define make-string ocotillo.runtime.string_runtime..make_string)
    (define string ocotillo.runtime.string_runtime..string)
    (define string-length ocotillo.runtime.string_runtime..string_length)
    (define string-ref ocotillo.runtime.string_runtime..string_ref)
    (define string-set! ocotillo.runtime.string_runtime..string_set_bang)
    (define string=? ocotillo.runtime.string_runtime..string_eq_q)
    (define string<? ocotillo.runtime.string_runtime..string_lt_q)
    (define string>? ocotillo.runtime.string_runtime..string_gt_q)
    (define string<=? ocotillo.runtime.string_runtime..string_le_q)
    (define string>=? ocotillo.runtime.string_runtime..string_ge_q)
    (define substring ocotillo.runtime.string_runtime..substring)
    (define string-append ocotillo.runtime.string_runtime..string_append)
    (define string->list ocotillo.runtime.string_runtime..string_to_list)
    (define list->string ocotillo.runtime.string_runtime..list_to_string)
    (define string-copy ocotillo.runtime.string_runtime..string_copy)
    (define string-copy! ocotillo.runtime.string_runtime..string_copy_bang)
    (define string-fill! ocotillo.runtime.string_runtime..string_fill_bang)
    (define string->vector ocotillo.runtime.string_runtime..string_to_vector)
    (define vector->string ocotillo.runtime.string_runtime..vector_to_string)
    (define string-map ocotillo.runtime.string_runtime..string_map)
    (define string-for-each ocotillo.runtime.string_runtime..string_for_each)
    (define char? ocotillo.runtime.string_runtime..char_q)
    (define char=? ocotillo.runtime.string_runtime..char_eq_q)
    (define char<? ocotillo.runtime.string_runtime..char_lt_q)
    (define char>? ocotillo.runtime.string_runtime..char_gt_q)
    (define char<=? ocotillo.runtime.string_runtime..char_le_q)
    (define char>=? ocotillo.runtime.string_runtime..char_ge_q)
    (define char->integer ocotillo.runtime.string_runtime..char_to_integer)
    (define integer->char ocotillo.runtime.string_runtime..integer_to_char)

    ;; ---------------------------------------------------------------------------
    ;; Bytevectors
    ;; ---------------------------------------------------------------------------
    ;; Implemented in `ocotillo/runtime/bytevectors.py`. Bytevectors are
    ;; Python `bytearray` objects.

    (define bytevector ocotillo.runtime.bytevectors..bytevector)
    (define bytevector? ocotillo.runtime.bytevectors..bytevector_q)
    (define make-bytevector ocotillo.runtime.bytevectors..make_bytevector)
    (define bytevector-length ocotillo.runtime.bytevectors..bytevector_length)
    (define bytevector-u8-ref ocotillo.runtime.bytevectors..bytevector_u8_ref)
    (define bytevector-u8-set! ocotillo.runtime.bytevectors..bytevector_u8_set_bang)
    (define bytevector-copy ocotillo.runtime.bytevectors..bytevector_copy)
    (define bytevector-copy! ocotillo.runtime.bytevectors..bytevector_copy_bang)
    (define bytevector-append ocotillo.runtime.bytevectors..bytevector_append)
    (define utf8->string ocotillo.runtime.bytevectors..utf8_to_string)
    (define string->utf8 ocotillo.runtime.bytevectors..string_to_utf8)

    ;; ---------------------------------------------------------------------------
    ;; Ports and input/output
    ;; ---------------------------------------------------------------------------
    ;; Implemented in `ocotillo/runtime/ports.py`. Ports are Python file
    ;; objects; the current ports are parameters defaulting to `sys.stdin`,
    ;; `sys.stdout`, and `sys.stderr`.

    (define current-input-port ocotillo.runtime.ports..current_input_port)
    (define current-output-port ocotillo.runtime.ports..current_output_port)
    (define current-error-port ocotillo.runtime.ports..current_error_port)
    (define input-port? ocotillo.runtime.ports..input_port_q)
    (define output-port? ocotillo.runtime.ports..output_port_q)
    (define textual-port? ocotillo.runtime.ports..textual_port_q)
    (define binary-port? ocotillo.runtime.ports..binary_port_q)
    (define port? ocotillo.runtime.ports..port_q)
    (define input-port-open? ocotillo.runtime.ports..input_port_open_q)
    (define output-port-open? ocotillo.runtime.ports..output_port_open_q)
    (define close-port ocotillo.runtime.ports..close_port)
    (define close-input-port ocotillo.runtime.ports..close_input_port)
    (define close-output-port ocotillo.runtime.ports..close_output_port)
    (define call-with-port ocotillo.runtime.ports..call_with_port)
    (define open-input-string ocotillo.runtime.ports..open_input_string)
    (define open-output-string ocotillo.runtime.ports..open_output_string)
    (define get-output-string ocotillo.runtime.ports..get_output_string)
    (define open-input-bytevector ocotillo.runtime.ports..open_input_bytevector)
    (define open-output-bytevector ocotillo.runtime.ports..open_output_bytevector)
    (define get-output-bytevector ocotillo.runtime.ports..get_output_bytevector)
    (define eof-object ocotillo.runtime.ports..eof_object)
    (define eof-object? ocotillo.runtime.ports..eof_object_q)
    (define read-char ocotillo.runtime.ports..read_char)
    (define peek-char ocotillo.runtime.ports..peek_char)
    (define read-line ocotillo.runtime.ports..read_line)
    (define read-string ocotillo.runtime.ports..read_string)
    (define char-ready? ocotillo.runtime.ports..char_ready_q)
    (define read-u8 ocotillo.runtime.ports..read_u8)
    (define peek-u8 ocotillo.runtime.ports..peek_u8)
    (define u8-ready? ocotillo.runtime.ports..u8_ready_q)
    (define read-bytevector ocotillo.runtime.ports..read_bytevector)
    (define read-bytevector! ocotillo.runtime.ports..read_bytevector_bang)
    (define newline ocotillo.runtime.ports..newline)
    (define write-char ocotillo.runtime.ports..write_char)
    (define write-string ocotillo.runtime.ports..write_string)
    (define write-u8 ocotillo.runtime.ports..write_u8)
    (define write-bytevector ocotillo.runtime.ports..write_bytevector)
    (define flush-output-port ocotillo.runtime.ports..flush_output_port)

    ;; ---------------------------------------------------------------------------
    ;; Pairs, lists, and vectors
    ;; ---------------------------------------------------------------------------
    ;; Implemented in `ocotillo/runtime/pairs.py`.

    (define cons ocotillo.runtime.pairs..cons)
    (define list ocotillo.runtime.pairs..scheme_list)
    (define pair? ocotillo.runtime.pairs..pair_q)
    (define null? ocotillo.runtime.pairs..null_q)
    (define car ocotillo.runtime.pairs..car)
    (define cdr ocotillo.runtime.pairs..cdr)
    (define caar ocotillo.runtime.pairs..caar)
    (define cadr ocotillo.runtime.pairs..cadr)
    (define cdar ocotillo.runtime.pairs..cdar)
    (define cddr ocotillo.runtime.pairs..cddr)
    (define list-ref ocotillo.runtime.pairs..list_ref)
    (define length ocotillo.runtime.pairs..scheme_length)
    (define append ocotillo.runtime.pairs..scheme_append)
    (define reverse ocotillo.runtime.pairs..reverse)
    (define set-car! ocotillo.runtime.pairs..set_car_bang)
    (define set-cdr! ocotillo.runtime.pairs..set_cdr_bang)
    (define vector? ocotillo.runtime.pairs..vector_q)
    (define make-vector ocotillo.runtime.pairs..make_vector)
    (define vector ocotillo.runtime.pairs..scheme_vector)
    (define vector-length ocotillo.runtime.pairs..vector_length)
    ;; `vector-ref` and `vector-set!` are imported above.
    (define vector->list ocotillo.runtime.pairs..vector_to_list)
    (define list->vector ocotillo.runtime.pairs..list_to_vector)
    (define vector-copy ocotillo.runtime.pairs..vector_copy)
    (define vector-copy! ocotillo.runtime.pairs..vector_copy_bang)
    (define vector-append ocotillo.runtime.pairs..vector_append)
    (define vector-fill! ocotillo.runtime.pairs..vector_fill_bang)

    (define raise ocotillo.runtime.control_runtime..raise_)

    ;; ---------------------------------------------------------------------------
    ;; Derived syntax with procedural transformers
    ;; ---------------------------------------------------------------------------
    ;; The transformers are in `ocotillo/lang/derived.py`. The definition
    ;; forms expand to `begin` forms of definitions, so they define locals when
    ;; they appear in a body.

    (define-syntax guard
      ;; (guard (var clause ...) body ...) with `cond`-style clauses. When no
      ;; clause matches, the object is re-raised to the outer handlers.
      (er-macro-transformer ocotillo.lang.derived..guard))

    (define-syntax parameterize
      (er-macro-transformer ocotillo.lang.derived..parameterize))

    (define-syntax define-record-type
      ;; (define-record-type <name> (constructor field ...) predicate
      ;;   (field accessor [modifier]) ...)
      ;; The constructor may also be #f (none) or a bare name (all fields).
      (er-macro-transformer ocotillo.lang.derived..define_record_type))

    (define-syntax define-values
      (er-macro-transformer ocotillo.lang.derived..define_values))

    (define-syntax let-values
      (er-macro-transformer ocotillo.lang.derived..let_values))

    (define-syntax let*-values
      (er-macro-transformer ocotillo.lang.derived..let_star_values))

    (define-syntax cond-expand
      (er-macro-transformer ocotillo.lang.derived..cond_expand))

    (define-syntax syntax-error
      ;; Raises a SyntaxError when expanded, typically from a syntax-rules template.
      (er-macro-transformer ocotillo.lang.derived..syntax_error))))
