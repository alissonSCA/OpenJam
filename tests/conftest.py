"""Os testes nunca leem nem gravam as preferências do usuário (~/.config/openjam)."""
import os
import tempfile

os.environ["OPENJAM_CONFIG"] = os.path.join(tempfile.mkdtemp(), "config.json")
