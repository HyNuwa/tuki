# ADR 0006 — Target payment and contract rail: Stellar

**Status:** proposed direction accepted by owner (2026-12-15); testnet spike and contract migration pending. Not approved for real funds.
**Supersedes:** [ADR 0003 — Red de pagos del MVP: Base](0003-red-de-pagos-base.md) for the active target network going forward. Historical Base Sepolia M1 evidence remains preserved as prior art, not deleted.
**Related skills:** `.agents/skills/agentic-payments/SKILL.md`, `.agents/skills/smart-contracts/SKILL.md`, `.agents/skills/assets/SKILL.md`, `.agents/skills/standards/SKILL.md`.

## Context

ADR 0003 selected Base (`eip155:84532` / `eip155:8453`) after the initial Celo Sepolia spike (ADR 0001). As Tuki pivots toward building the rest of the marketplace and agent-payment stack before finalizing the receipt-model training pipeline, the owner chose **Stellar** as the target network for upcoming payment rails and smart contracts.

Installed Stellar developer skills confirm the core primitives available on Stellar:

- **Network identifiers (CAIP-2):** `stellar:testnet` for development and `stellar:pubnet` for production.
- **Asset standard:** USDC via SEP-41 Stellar Asset Contract (SAC), requiring recipient and payer trustlines on testnet/pubnet.
- **Agentic payment protocols:**
  - **x402:** HTTP 402 paid APIs through a facilitator with fee-sponsored clients (clients do not need XLM).
  - **MPP (Machine Payments Protocol):** facilitator-free per-request payments (**Charge** mode via SAC) or channel-backed off-chain commits (**Session** mode) for high-frequency agents.
- **Smart contracts:** Rust (`#![no_std]`, `soroban-sdk`, `wasm32v1-none`, compiled with `stellar contract build`), with TTL-rented storage and host-enforced protection against `delegatecall` and cross-contract reentrancy.

## Decision

1. **Stellar is the active target network** for new payment-rail and escrow/contract work (`stellar:testnet` first; `stellar:pubnet` only after testnet end-to-end verification and separate authorization).
2. **Preserve existing Base artifacts as historical baseline** until Stellar replacements are verified; do not break or silently delete existing `packages/contracts/` or `spikes/s0-x402-celo-sepolia/` evidence in this decision.
3. **Evaluate x402 vs MPP Charge/Session** on `stellar:testnet` behind the existing `PaymentRail` boundary before committing to a single settlement mode.
4. **Keep off-chain receipt storage and extraction decoupled** from the payment blockchain, consistent with ADR 0001, ADR 0003 and ADR 0005.
5. **Maintain project skill alignment:** official `stellar/stellar-dev-skill` skills are locked in `skills-lock.json`; no Base-specific skills are installed.

## Tradeoffs and open risks

- **New contract toolchain:** migrating escrow/settlement from Solidity/Foundry (EVM) to Rust/`soroban-sdk`/`stellar-cli` requires explicit TTL management, storage rent accounting and SEP-41 SAC integration.
- **Testnet funding and facilitator dependencies:** Circle's testnet USDC faucet requires interactive human verification, and x402 depends on facilitator availability unless MPP Charge/Session is selected.
- **No live proof yet:** this ADR records direction only. End-to-end Stellar testnet settlement, contract tests and fee measurements remain unrun.

## Next steps

1. Run a bounded `stellar:testnet` x402 / MPP Charge spike behind `PaymentRail` without modifying existing Base historical tests.
2. Specify the Stellar contract equivalent for escrow/settlement (mapping M1 invariants to `soroban-sdk` auth, SEP-41 transfers and storage TTLs).
3. Update `odd/specs/` only after the testnet spike confirms concrete interfaces and costs.
