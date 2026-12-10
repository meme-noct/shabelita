"""アプリ名の綴りの訂正(shaberryta → shabelita)に伴う、ユーザーデータフォルダの移行。

v0.2.0 までは、OS のユーザーデータフォルダを旧名で作っていた
(例: Linux では ~/.local/share/shaberryta)。
新しい名前のフォルダがまだなく、旧名のフォルダがあれば、丸ごとコピーする。

ユーザーデータフォルダは HOME を決めるときに読む .env の置き場所でもあるため、
HOME を決める前に、HOME を別の場所にしているかどうかに関わらず移す。

元のフォルダは消さない。新しい名前のフォルダができた後は何もしないため、移行済みのマークは付けない。
"""

import os
import shutil
import tempfile
from pathlib import Path

from shabelita.migration.legacy_layout import MigrationError, MigrationReport

OLD_APP_NAME = "shaberryta"


def v_0_3_migrate_renamed_user_data_dir(old_dir: Path, new_dir: Path) -> MigrationReport:
    """旧名のユーザーデータフォルダを新しい名前のフォルダへコピーする。

    コピーの途中で失敗したら、作りかけのフォルダを残さずに MigrationError にする。
    """
    report = MigrationReport()
    if new_dir.exists() or not old_dir.is_dir():
        return report
    try:
        new_dir.parent.mkdir(parents=True, exist_ok=True)
        tmp_dir = Path(
            tempfile.mkdtemp(dir=new_dir.parent, prefix=f".{new_dir.name}.", suffix=".tmp")
        )
        try:
            # copytree はコピー先が存在しないことを求めるので、一時フォルダの中に作ってから移す
            staged = tmp_dir / new_dir.name
            shutil.copytree(old_dir, staged)
            os.replace(staged, new_dir)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
    except OSError as e:
        raise MigrationError(
            f"旧名のデータフォルダのコピーに失敗しました: {old_dir} → {new_dir}: {e}"
        ) from e
    report.messages.append(
        f"旧名のデータフォルダからコピーしました: {old_dir} → {new_dir}"
        "(確認後、元は消してかまいません)"
    )
    return report
