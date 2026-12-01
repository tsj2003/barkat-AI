# models/adapters/ — dukaan-private adapter slot

Ek dukaan ka HAAN fine-tune yahan aayega: `models/adapters/<shop_slug>/`.
Gupta ke parties Sharma ki kitab me kabhi nahi milte — har dukaan ka
adapter alag, base weights frozen (LoRA/PEFT only).

Aaj: khaali slot hai, jaan-bujh ke. `scripts/train_munim.py --base
qwen3-0.6b` pehla adapter yahan likhega (`bol-munim-qwen/`).
