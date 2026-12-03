# Evidence for a command link, mapped to the schemes that ask for it

A manufacturer or operator who enforces MAVLink 2 signing is usually doing it because
somebody asked them to: a defence customer, a regulator, or an airworthiness process.
Those schemes do not ask "is signing on?". They ask for evidence that a control works,
and they ask it in their own vocabulary.

This note maps the measurement in `papers/paper5-prevalidation` onto four of those
vocabularies, so that the same test produces evidence a reviewer can file. It is a
documentation exercise: it does not certify anything, and nothing in this repository is
an assessment or an audit.

## What is actually being evidenced

One narrow claim, stated carefully:

> On link *L*, with a signing key provisioned, a correctly formed MAVLink 2 request that
> is not signed is **not acted on**, while a correctly signed one on the same link is,
> and the vehicle was alive throughout.

Three things make that claim auditable rather than asserted, and all three come from the
paper's evidence standard (E1–E5):

1. **A negative result is evidenced, not inferred.** Silence is not refusal. The record
   carries a liveness witness and a signed positive control on the same link, so a dead
   link cannot be filed as a working control.
2. **The verdict was predicted before the run**, from a policy model, so the test can
   fail.
3. **The record is machine-checkable.** `scripts/p5_evidence_audit.py` re-scores every
   published refusal against the standard, so a reviewer can re-derive the claim rather
   than take the summary on trust.

`mavaudit verify` runs the same check against a link the operator owns, with the
operator's own key, and answers `ENFORCED`, `EXPOSED` or `INCONCLUSIVE`. It never
reports a link as good by default: an inconclusive run stays inconclusive.

## UK Defence Cyber Certification (DCC)

DCC is the MOD's supplier certification, delivered by IASME through assured
Certification Bodies, and built on Defence Standard 05-138. It runs at four levels, 0 to
3, with 3, 101, 139 and 144 controls; all levels require Cyber Essentials, and Levels 2
and 3 require Cyber Essentials Plus. ISN 2026-02 covers its use as assurance of the
control requirements under DEFCON 658.

Two cautions before any mapping is used:

- DCC assesses the **organisation**, not a product. A command-link test is evidence for
  a control an organisation claims to operate; it is not a route to certification, and a
  supplier cannot certify itself with it.
- The control set is the assessor's, not ours. The mapping below is by control *theme*,
  because quoting control numbers from a scheme document we are not licensed to
  reproduce would be worse than useless if the numbering moved.

| DCC control theme | What the command-link test contributes |
|---|---|
| Access control and authentication of interfaces | Direct evidence that an unauthenticated peer on a named transport is refused, with the refusal evidenced rather than inferred |
| Secure configuration | The port-to-channel mapping is configuration, and the board census shows the default is not the configuration in the field |
| Asset and interface inventory | An enumeration of every MAVLink-carrying port on the platform, and which of them enforce signing |
| Vulnerability and patch management | A worked example of validating a security patch *before* merge, with the result recorded |
| Supplier assurance | An artefact a supplier can hand up the chain: a dated, reproducible test of a named build |

What this does **not** evidence: key management, physical security, personnel, or
anything about the ground station. A link that enforces signing with a key that everyone
has is still a link anyone can command.

## Airworthiness security: DO-326A / ED-202A and friends

DO-326A / ED-202A, *Airworthiness Security Process Specification*, defines airworthiness
security as protecting the aircraft from unauthorized interaction, and runs a security
process alongside the safety process. EASA's AMC 20-42 sets out how to use ED-202A with
its companions ED-203A (methods) and ED-204 (continuing airworthiness).

The command link is a textbook *unauthorized interaction* surface, and the mapping is
unusually clean:

| ED-202A / DO-326A activity | Contribution |
|---|---|
| Security scope and asset identification | The channel-to-port census: which interfaces exist, on which board, in which configuration |
| Threat condition identification | An unsigned peer on a network-carried channel, which the census shows is the documented configuration on Linux boards |
| Security risk assessment | The breadth result: what an unsigned peer can reach, measured by class, rather than assumed |
| Security measure verification | The refusal evidence standard: a verification that can fail, with liveness and positive controls |
| Continuing airworthiness (ED-204 / DO-355) | `mavaudit verify` re-run after a firmware change, since the exemption follows configuration and can move without the code changing |

The honest caveat: this work is in simulation and on a Linux build, and airworthiness
evidence is about the thing that flies. A SITL result is an input to a security risk
assessment, not a substitute for one.

## EU Cyber Resilience Act

The CRA places essential cybersecurity requirements on products with digital elements
placed on the EU market, including protection against unauthorised access and secure
default configuration. Two of its themes bear directly on this work:

- **Secure by default.** The census is the measurement that matters here: a default is
  only secure if it survives the configuration the documentation tells the user to
  apply. On Linux boards it did not.
- **Vulnerability handling and reporting.** The pre-merge validation and the public
  record are the shape of evidence a vulnerability-handling process is expected to
  produce.

Dates and obligations under the CRA are not reproduced here on purpose: they are the
kind of fact that moves, and a supplier should take them from the regulation and their
own legal advice rather than from a lab note.

## What a buyer should ask for

The practical output of all of the above is a short list of questions a buyer can put to
a drone supplier, each answerable with evidence rather than assurance:

1. Which ports on this airframe carry MAVLink, in the configuration you ship?
2. With a key provisioned, which of those ports accept an unsigned frame, and how do you
   know — what did you observe, and how did you rule out a dead link?
3. What does the aircraft do if someone sends `SETUP_SIGNING` unsigned?
4. Who holds the signing key, and what happens when it is lost?
5. Show me the test, dated, against the build you shipped.

Question 2 is the one that separates a supplier who has measured from one who has read
the documentation, and it is the question this repository exists to make answerable.

## Provenance

Scheme facts above were checked on 3 December 2026 against IASME's DCC pages and the
MOD's ISN 2026-02, against EASA AMC 20-42 and the ED-202A/DO-326A document records, and
against the CRA's own text. Control numbering, prices and dates are deliberately not
reproduced. Where a scheme document is not public, the mapping is by theme only.
