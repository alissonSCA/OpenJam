"""Os testes nunca leem nem gravam as preferências nem os dados do usuário
(~/.config/openjam, ~/.local/share/openjam)."""
import os
import tempfile

os.environ["OPENJAM_CONFIG"] = os.path.join(tempfile.mkdtemp(), "config.json")
os.environ["OPENJAM_DATA"] = tempfile.mkdtemp()
os.environ["OPENJAM_IDIOMA"] = "pt"          # os textos conferidos nos testes são os originais
