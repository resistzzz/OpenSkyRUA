# Security policy

## Reporting a vulnerability

Please **do not open a public GitHub issue** for a security vulnerability.

Once the repository is public, use GitHub's private vulnerability reporting:
open the repository's **Security** tab and choose **Report a vulnerability**.
If that is not available, contact the maintainers privately through the
repository's listed security contact rather than posting details publicly.

Please include:

- the affected version or commit;
- a minimal reproduction, if possible;
- the impact and what an attacker could achieve;
- whether hardware, real credentials, or only the simulator were involved.

We aim to acknowledge reports promptly and will coordinate disclosure with you.
There is no bug bounty.

## Scope

In scope:

- a way for a model-generated command to bypass parser, capability, or
  `SafetyGate` checks and reach an actuator;
- credential leakage from provider error messages, logs, summaries, or
  `.env`-style handling in code paths owned by this project;
- MCP stdio protocol issues that let a client execute unvalidated actions or
  read data outside what the tools intentionally return;
- command injection in the bridge command or other local process handling;
- safety-relevant failures of dry-run mode (actuation during a dry-run) or stop
  handling in code owned by this project;
- path traversal or overwriting through run directories, frames, or the
  `--run-dir` handling.

Out of scope or shared responsibility:

- physical robot collisions and hardware failures. OpenSkyRUA is not a certified
  safety system; hardware e-stops, driver safety, and site risk assessment are
  the operator's responsibility;
- vulnerabilities in model providers, MCP clients, ROS 2, Nav2, or robot drivers;
- adapters supplied by third parties or examples that depend on external
  services;
- unsafe robot limits or `--yes` choices made by the operator;
- denial of service from very large prompts, local resource exhaustion, or a
  malicious local MCP client that the operator chose to run;
- a resumed run after process termination: tokens already sent to a provider
  cannot be recalled, and an in-flight hardware action may continue.

## Security model summary

- The model outputs only text command lines. The line grammar, parser, robot
  spec, and deterministic gate define what can actuate.
- The bridge is trusted local code. This project does not sandbox the robot
  process.
- Provider keys are read from environment variables and are scrubbed from
  logged error text; they are never intentionally written to run files or
  prompts.
- The MCP server uses stdio only and has no authentication or network listener.
  Only run it for clients you trust.
- Dry-run is the default in `run` and `mcp`; live actuation requires an explicit
  flag. Confirmation-required actions fail closed without an interactive
  confirmer or `--yes`.
- See [docs/safety.md](docs/safety.md) for the complete safety discussion and
  limitations.

## Supported versions

This is a pre-1.0 project. Security fixes are made on the default branch; there
are no maintained backport branches yet. Always use the latest commit until a
release process is established.
