/** Each demo plays its steps one at a time in a new session, then leaves an example to edit. */
export const demos = new Map([
  ["scheme-packages", {
    title: "Scheme packages with Akku",
    description: "Get the quotient and remainder from one division using SRFI-8.",
    steps: [
      `;; A Scheme procedure can return two values at once. To give each one
;; a name, we'll use receive, provided by a library called SRFI 8.
;; Install the library from Akku for this session.
(install-scheme-package '(srfi 8))`,
      `;; Then import it.
(import (srfi 8))`,
      `;; values returns 19 and 23 together. receive names them a and b
;; so we can add them. The result is 42.
(receive (a b) (values 19 23) (+ a b))`,
    ],
    example: `;; 17 divided by 5 gives 3 with 2 left over. Try changing 17.
(receive (quotient remainder) (floor/ 17 5) (list quotient remainder))`,
  }],
  ["python-packages", {
    title: "Python packages with micropip",
    description: "Use Python’s humanize package to add commas to a number.",
    steps: [
      `;; Install humanize from PyPI, the Python package index, for this session.
(install-python-package "humanize")`,
      `;; Bring just its intcomma function into Scheme.
(import (only humanize intcomma))`,
      `;; Call it like a Scheme procedure. It returns the text "1,234,567".
(intcomma 1234567)`,
    ],
    example: `;; Try your own number and see where the commas go.
(intcomma 987654321)`,
  }],
  ["pattern-macros", {
    title: "Pattern macros",
    description: "Define a shorthand for transforming every item in a list.",
    steps: [
      `;; Give Scheme a new form, list-of. The rule matches an expression
;; and a clause like (n in numbers), then rewrites them as a call to map.
(define-syntax list-of
  (syntax-rules (in)
    ((_ expr (x in xs))
     (map (lambda (x) expr) xs))))`,
      `;; Here map applies (* n n) to each number, giving (1 4 9 16 25).
(list-of (* n n) (n in '(1 2 3 4 5)))`,
    ],
    example: `;; This time we add 10 to each number. Try doubling each one instead.
(list-of (+ n 10) (n in '(1 2 3)))`,
  }],
  ["lazy-streams", {
    title: "Lazy streams",
    description: "Take a few values from an infinite sequence.",
    steps: [
      `(import (scheme lazy))`,
      `;; Each pair holds a number and a promise. delay postpones the call
;; that builds the rest of the sequence, so counting can go on forever.
(define (count-from n)
  (cons n (delay (count-from (+ n 1)))))`,
      `;; Keep the current number and use force to get the next pair.
;; Stop when the requested count reaches zero.
(define (take-stream n stream)
  (if (zero? n) '()
      (cons (car stream)
            (take-stream (- n 1) (force (cdr stream))))))`,
      `;; Start at 1 and collect five numbers into a list.
(take-stream 5 (count-from 1))`,
    ],
    example: `;; Start at 10 this time. Change 8 to choose how many numbers to take.
(take-stream 8 (count-from 10))`,
  }],
]);
