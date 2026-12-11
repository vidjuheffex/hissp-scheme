# SRFI 192

`(srfi 192)` saves and restores the position of a seekable port with
`port-position` and `set-port-position!`. Binary positions are byte offsets.
Text positions can be saved and restored across multibyte characters and
Scheme reader lookahead. Test for seeking with `port-has-set-port-position!?`.
