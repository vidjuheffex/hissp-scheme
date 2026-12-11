# SRFI 215

`(srfi 215)` provides the Central Log Exchange. Its default callback retains
the most recent 64 messages and replays them in order when a callback is installed.
