"""train.py helpers on a tiny fake dataset (no training, no downloads)."""

import os

import pytest

import train


def _make_split(root, split, labels):
    """labels: list of label-file contents, one image per entry."""
    (root / split / "images").mkdir(parents=True)
    (root / split / "labels").mkdir(parents=True)
    for i, text in enumerate(labels):
        (root / split / "images" / f"img{i}.jpg").write_bytes(b"x")
        (root / split / "labels" / f"img{i}.txt").write_text(text, encoding="utf-8")


@pytest.fixture
def dataset(tmp_path):
    data = tmp_path / "D-Fire" / "data"
    _make_split(data, "train", ["0 0.5 0.5 0.2 0.2\n1 0.3 0.3 0.1 0.1\n", "", "1 0.5 0.5 0.4 0.4\n"])
    _make_split(data, "val", ["1 0.5 0.5 0.2 0.2\n"])
    _make_split(data, "test", ["0 0.5 0.5 1.05 0.2\n", "abc\n"])
    return tmp_path / "D-Fire"


def test_yolo_offline_set_on_import():
    assert os.environ.get("YOLO_OFFLINE") == "1"


def test_class_ids_match_dfire():
    assert train.CLASS_NAMES == {0: "smoke", 1: "fire"}


def test_resolve_dataset_accepts_root_or_data_dir(dataset):
    assert train.resolve_dataset(str(dataset)) == (dataset / "data").resolve()
    assert train.resolve_dataset(str(dataset / "data")) == (dataset / "data").resolve()


def test_resolve_dataset_missing_raises(tmp_path):
    with pytest.raises(train.TrainError, match="not found"):
        train.resolve_dataset(str(tmp_path / "nope"))


def test_check_dataset_counts(dataset):
    lines = []
    stats = train.check_dataset(dataset / "data", printer=lines.append)
    tr = stats["train"]
    assert (tr.images, tr.labels, tr.empty_labels) == (3, 3, 1)
    assert tr.boxes == {0: 1, 1: 2}
    assert stats["test"].bad_lines == 2  # out-of-range box + garbage line
    assert len(lines) == 3


def test_check_dataset_missing_split_raises(dataset):
    import shutil

    shutil.rmtree(dataset / "data" / "val")
    with pytest.raises(train.TrainError, match="Missing"):
        train.check_dataset(dataset / "data", printer=lambda _: None)


def test_write_data_yaml_uses_local_path(dataset, tmp_path):
    y = train.write_data_yaml(dataset / "data", tmp_path / "out")
    text = y.read_text(encoding="utf-8")
    assert (dataset / "data").as_posix() in text
    assert "/kaggle" not in text
    assert "0: smoke" in text and "1: fire" in text


def test_unique_output_path_never_overwrites(tmp_path):
    target = tmp_path / "fire_smoke.pt"
    assert train.unique_output_path(target) == target
    target.write_bytes(b"old")
    other = train.unique_output_path(target)
    assert other != target and other.name.startswith("fire_smoke_")
    assert target.read_bytes() == b"old"


def test_check_mode_cli(dataset, capsys):
    assert train.main(["--check", "--data", str(dataset)]) == 0
    assert "Dataset check PASSED" in capsys.readouterr().out


def test_missing_weights_is_clean_error(dataset, tmp_path, capsys):
    rc = train.main(["--data", str(dataset), "--weights", str(tmp_path / "none.pt")])
    assert rc == 2
    assert "Weights not found" in capsys.readouterr().err


def test_checkpoint_finished_detects_epoch_minus_one(tmp_path):
    torch = pytest.importorskip("torch")
    done, running = tmp_path / "done.pt", tmp_path / "running.pt"
    torch.save({"epoch": -1}, done)
    torch.save({"epoch": 7}, running)
    assert train.checkpoint_finished(done) is True
    assert train.checkpoint_finished(running) is False


def test_resume_of_finished_run_refused(dataset, tmp_path, monkeypatch, capsys):
    """Regression: resuming a finished run must not start a coco8 training."""
    torch = pytest.importorskip("torch")
    monkeypatch.setattr(train, "RUNS_DIR", tmp_path / "runs")
    weights = tmp_path / "runs" / "myrun" / "weights"
    weights.mkdir(parents=True)
    torch.save({"epoch": -1}, weights / "last.pt")
    rc = train.main(["--data", str(dataset), "--resume", "--name", "myrun"])
    assert rc == 2
    assert "already finished" in capsys.readouterr().err


def test_bad_fraction_rejected():
    with pytest.raises(SystemExit):
        train.parse_args(["--fraction", "0"])
