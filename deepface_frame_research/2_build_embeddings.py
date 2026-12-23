"""Build a frozen gallery only from enrollment files."""
import json
import numpy as np
from common import DATABASE, PEOPLE, MODEL, KNOWN, POSES, load_config, read_json, sha256


def main():
    import cv2
    from vision import represent
    cfg = load_config()
    people = read_json(PEOPLE, {})
    if set(people) != set(KNOWN):
        raise RuntimeError("Daftarkan tepat K01 sampai K05 sebelum membangun embedding")
    expected = len(POSES) * int(cfg["enrollment"]["images_per_pose"])
    embeddings, labels, hashes = [], [], []
    for pid in KNOWN:
        name = people[pid]["name"]
        files = sorted((DATABASE / name).glob("*.png"))
        if len(files) != expected:
            raise RuntimeError(f"{pid}: {len(files)} bukan {expected} gambar")
        for i, path in enumerate(files, 1):
            crop = cv2.imread(str(path))
            if crop is None:
                raise RuntimeError(f"Gambar rusak: {path}")
            embeddings.append(represent(crop, cfg))
            labels.append(name)
            hashes.append(sha256(path))
            print(f"{pid} {i}/{expected}", end="\r", flush=True)
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(MODEL, embeddings=np.stack(embeddings), labels=np.array(labels), hashes=np.array(hashes), model_config=np.array(json.dumps(cfg["model"], sort_keys=True)), participants=np.array(json.dumps(people, sort_keys=True)))
    print(f"\n[OK] {len(labels)} embedding: {MODEL}")


if __name__ == "__main__":
    main()
