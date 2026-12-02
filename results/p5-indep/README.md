# Paper 5, E5 independent variation (shifted ports)

The two runs of the main campaign (`results/pr34780`) use identical commands, so they
test the determinism of the harness, not independent replication. This run re-executes
the two discriminating configurations (E and F) with a different set of serial slots and
TCP/UDP ports (SERIAL1/2 on tcp:4/tcp:5 -> ports 5764/5765; UDP 14701), on the same host
and binaries.

Result: 24/24 cases agree with the predicted policy, 0 inconclusive. master answers
unsigned reads on channel 0, the PR rejects them, channel 1 rejects on both. The verdict
does not depend on the particular port numbers used in the main campaign.

    python scripts/p5_indep.py --master ~/ap-master --pr ~/ap-pr --runs 1
