# Style Blueprint: Exemplar Finding (SOURCE_CODE)
**Platform:** HackenProof
**Rating:** 5/5 Stars

## Why This Structure Was Rated 5 Stars
- Clear role separation and prerequisites.
- Impact stated in opening paragraph without hypothetical wording.
- Verifiable, step-by-step reproduction commands.

---
## Structural Blueprint Template

# Request-fee double payout in `EvmHost.dispatchIncoming(GetResponse)` / `HandlerV2.handleGetRequestTimeouts` allows a permissionless caller to collect the same request fee twice from the host pool

Hyperbridge's ISMP Get lifecycle lets a requester contract dispatch a cross-chain read with an escrowed fee (`EvmHost.dispatch(DispatchGet)`, `EvmHost.sol:974`), paid once — to the relayer who delivers the response (`dispatchIncoming`, `EvmHost.sol:824-847`) or, if no response arrives, back to the requester against a non-membership proof of the `ResponseReceipts` key (`HandlerV2.handleGetRequestTimeouts`, `HandlerV2.sol:293-322`). Users are relayers and requester contracts; entrypoints `handleGetResponses` (`HandlerV2.sol:217`), `handleGetRequestTimeouts` (`HandlerV2.sol:293`) and `handleConsensus` (`HandlerV2.sol:144`) carry only the `notFrozen` modifier — no caller role check; the asset at stake is the host contract's fee-token pool (economic value, not PII); auth state is public/permissionless.

**An attacker who both requests and relays their own GET collects the same fee twice from the host pool** — once as relayer on response delivery, once more as the "timeout refund" against an exclusion proof taken from an unrelated state machine. Per cycle: attacker `+1 × fee`, host pool `−1 × fee`, repeatable for every fee-bearing request the attacker dispatches. The demonstrated loss is the fee paid per request; escrowed principal and response data on this path are untouched.

**Affected asset:** fee tokens held by the deployed `EvmHost` (Get-request fee-payout accounting).
**Type:** improper enforcement of behavioral workflow — one escrowed fee, two payouts.

**Root cause 1 — fee paid without consuming the commitment.** `dispatchIncoming(GetResponse, relayer)` (`EvmHost.sol:824`) reads `_requestCommitments[commitment].fee` and pays it to the relayer (`EvmHost.sol:841-845`), then returns without deleting the commitment. The sibling branch does consume it: `dispatchTimeOut` (`EvmHost.sol:856-883`) runs `delete _requestCommitments[commitment]` (`EvmHost.sol:862`) *before* the refund transfer (`EvmHost.sol:874`). Delivery's replay guard protects only the response (`_responseReceipts` written at `EvmHost.sol:827-831`, checked as `DuplicateMessage` at `HandlerV2.sol:244`) — never the fee — so the later refund still finds `fee` and pays it again.

**Root cause 2 — timeout proof not bound to the state machine that should hold the receipt.** `handleGetRequestTimeouts` (`HandlerV2.sol:293-322`) fetches the commitment by `message.height` (`HandlerV2.sol:299`) and verifies trie non-membership of `RESPONSE_RECEIPTS_STORAGE_PREFIX ‖ commitment` (`HandlerV2.sol:312-317`). It never compares `message.height.stateMachineId` to `request.source`/`request.dest`, and never reads the host-local receipt accessor (`responseReceipts`, `EvmHost.sol:524-525`). The only proof check is `PolkadotTrie.VerifyProof`, an `internal pure` function of the supplied root (`@polytope-labs/solidity-merkle-trees/src/PolkadotTrie.sol:60`); machine identity is used solely as a storage key. Roots register through the permissionless `handleConsensus` (`HandlerV2.sol:144-163`). Any registered root — a different machine, or the right machine at a height lacking the key — therefore proves "no receipt".

---

### Proof of Concept

1. `git clone https://target-system.example.com/polytope-labs/hyperbridge && cd hyperbridge && git checkout 6ef9d6c`
2. Add the bundled `FeeDoublePayoutTest.sol` to `evm/tests/foundry/` (driver: `poc_fee_double_payout.sh`).
3. `cd evm && forge test --match-contract FeeDoublePayoutTest -vv` → **9 passed, 0 failed**.
4. `test_CrossStateMachineTimeoutAfterDelivery_DoublePays` (`FeeDoublePayoutTest.sol:169-212`): escrow the fee (`_dispatchGet`, `:170-171`), deliver via permissionless `handleGetResponses` (`_deliverResponse`, `:172`, helper `:75-94`) — relayer receives `FEE`; commitment asserted still populated with its fee (`:177-180`).
5. Call `handleGetRequestTimeouts` with an exclusion proof at `StateMachineHeight(3000, 5)` — neither the request's `source` nor its `dest` — registered at `:190-197` via `setConsensusState` (`EvmHost.sol:776`, admin-restricted); call at `:201`.
6. Assert: refund `== FEE` (`:204`), relayer keeps `FEE` (`:205`), host `== hostAfterDeliver − FEE` (`:206-211`) → host paid `2 × FEE` for one request.
7. Production registration path: `test_ProductionHandleConsensusRegistration_DoublePays` (`:255-308`) registers the timeout root via permissionless `handleConsensus` (`:290` / `HandlerV2.sol:144`) and the same double payout occurs (`:297`, asserts `:300-306`).
8. Full run + fee-transfer trace: `bash poc_fee_double_payout.sh`.

### Execution & Trace

```bash
cd evmforge
forge test --match-contract FeeDoublePayoutTest -vv # 9/9
bash poc_fee_double_payout.sh # same run + -vvvv fee trace


Ran 9 tests for tests/foundry/FeeDoublePayoutTest.sol:FeeDoublePayoutTest
[PASS] testBaselineDeliveryAndReceipt() (gas: 258121)
[PASS] testReplayByOtherRelayerRejected() (gas: 319407)
[PASS] testReplayRejected() (gas: 341846)
[PASS] testTamperedBodyRejected() (gas: 188322)
[PASS] testTamperedDestinationRejected() (gas: 188264)
[PASS] test_Control_SameMachineMembershipTimeoutReverts() (gas: 821655)
[PASS] test_CrossStateMachineTimeoutAfterDelivery_DoublePays() (gas: 895062)
[PASS] test_ProductionHandleConsensusRegistration_DoublePays() (gas: 1003090)
[PASS] test_SameMachineIdRootWithoutReceipt_AlsoPays() (gas: 835300)
Suite result: ok. 9 passed; 0 failed; 0 skipped

== fee transfer trace for the cross-machine double payout ==
 ├─ [14836] FeeToken::transferFrom(FeeDoublePayoutTest → TestHost, 10000000000000000000 [1e19]) # fee escrowed in
 ├─ [174552] HandlerV2::handleGetResponses(...) height {stateMachineId: 2000, height: 2}
 │   ├─ [29938] FeeToken::transfer(0x...bEEF, 10000000000000000000 [1e19]) # payout 1/2 → relayer
 ├─ [134642] HandlerV2::handleGetRequestTimeouts(...) height {stateMachineId: 3000, height: 5},
 │   proof [0x7f21526573706f6e73655265636569707473...]
 │   ├─ [29938] FeeToken::transfer(FeeDoublePayoutTest, 10000000000000000000 [1e19]) # payout 2/2 → requester

```

---

### Demonstration
![poc_fee_double_payout.gif — FeeDoublePayoutTest 9/9 green plus the fee-transfer trace showing both payouts](https://yourimageshare.com/ib/YEYjrKptbg.gif)


Fixture notes: response and cross/same-machine timeout roots are seeded with the admin-restricted `setConsensusState` (`EvmHost.sol:776`) for a self-contained fixture; the production test seeds the timeout root via permissionless `handleConsensus` instead (`FeeDoublePayoutTest.sol:290`). Both routes write the same `_stateCommitments` map that `handleGetRequestTimeouts` reads (`HandlerV2.sol:299`). Negative control: a membership proof of the receipt key reverts `InvalidProof` (`HandlerV2.sol:317`) with the host balance unchanged (`FeeDoublePayoutTest.sol:160`) — the verifier is sound; the missing machine binding and surviving commitment are the bug.
