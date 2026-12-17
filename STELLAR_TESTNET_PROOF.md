# Stellar Full Orbit — Live Testnet Escrow Proof (Friendbot + Horizon)

- **Network**: `Stellar Testnet` (`https://horizon-testnet.stellar.org`)
- **Executed At (UTC)**: `2026-12-16T15:05:34.960122+00:00`
- **Live Horizon Re-Verified At (UTC)**: `2026-12-17T10:31:52.790009+00:00` (`9/9` checks passed, `6/6` transactions confirmed successful on live Horizon — see [`examples/live_horizon_verification.json`](examples/live_horizon_verification.json))
- **Client Account (ephemeral testnet)**: `GCQVBHDVCRHI33R3UFRW6IY5IEE3UN2L7EYECXBWTRQZT5M25JMR5YHN` (`10000.0000000` -> `9974.9999700` XLM)
- **Agent Account (ephemeral testnet)**: `GAMZCEYMYKBALT7BOW2XP4WFDYI5CBG3SRYMP4SA3GTFUTPROSMU3CYN` (`10000.0000000` -> `10024.9999900` XLM)

## Verifiable On-Chain Stellar Testnet Transactions

| Step | Action | Amount | Tx Hash | Horizon / Stellar Expert |
|---|---|---:|---|---|
| 1 | Friendbot Fund Client | 10,000 XLM | `cba3a8b49721972b0dabf4534dcbc2a7222cea68f1c0df703eac3271f3ca3176` | [Horizon](https://horizon-testnet.stellar.org/transactions/cba3a8b49721972b0dabf4534dcbc2a7222cea68f1c0df703eac3271f3ca3176) / [Explorer](https://stellar.expert/explorer/testnet/tx/cba3a8b49721972b0dabf4534dcbc2a7222cea68f1c0df703eac3271f3ca3176) |
| 2 | Friendbot Fund Agent | 10,000 XLM | `5af38588e994a0e5c14007a1913d5974e5f83d43996c552896488318bde8cd46` | [Horizon](https://horizon-testnet.stellar.org/transactions/5af38588e994a0e5c14007a1913d5974e5f83d43996c552896488318bde8cd46) / [Explorer](https://stellar.expert/explorer/testnet/tx/5af38588e994a0e5c14007a1913d5974e5f83d43996c552896488318bde8cd46) |
| 3 | Escrow Fund (`CreateClaimableBalance`) | 25 XLM | `e9fa6195980bc0c0944ebbea3a78f0944072bce229763a516c8b380e7af9157a` | [Horizon](https://horizon-testnet.stellar.org/transactions/e9fa6195980bc0c0944ebbea3a78f0944072bce229763a516c8b380e7af9157a) / [Explorer](https://stellar.expert/explorer/testnet/tx/e9fa6195980bc0c0944ebbea3a78f0944072bce229763a516c8b380e7af9157a) |
| 4 | Escrow Release (`ClaimClaimableBalance`) | 25 XLM | `47212cf7e3ba4d61ec3c0d13f8d1e36ec5f18be54c5af018b9a7c7f5bd2962ef` | [Horizon](https://horizon-testnet.stellar.org/transactions/47212cf7e3ba4d61ec3c0d13f8d1e36ec5f18be54c5af018b9a7c7f5bd2962ef) / [Explorer](https://stellar.expert/explorer/testnet/tx/47212cf7e3ba4d61ec3c0d13f8d1e36ec5f18be54c5af018b9a7c7f5bd2962ef) |
| 5 | Escrow Refund Lock (`CreateClaimableBalance`) | 10 XLM | `2f3b94ef2dfc771de2775d3ddb0cb776db245e9c987c0861a7dc63f773ccde03` | [Horizon](https://horizon-testnet.stellar.org/transactions/2f3b94ef2dfc771de2775d3ddb0cb776db245e9c987c0861a7dc63f773ccde03) / [Explorer](https://stellar.expert/explorer/testnet/tx/2f3b94ef2dfc771de2775d3ddb0cb776db245e9c987c0861a7dc63f773ccde03) |
| 6 | Escrow Refund Claim (`ClaimClaimableBalance`) | 10 XLM | `083f4681cf29b302fb3bb1febeee0c73fdf07882a0bd42a64283d5648973c1e9` | [Horizon](https://horizon-testnet.stellar.org/transactions/083f4681cf29b302fb3bb1febeee0c73fdf07882a0bd42a64283d5648973c1e9) / [Explorer](https://stellar.expert/explorer/testnet/tx/083f4681cf29b302fb3bb1febeee0c73fdf07882a0bd42a64283d5648973c1e9) |
