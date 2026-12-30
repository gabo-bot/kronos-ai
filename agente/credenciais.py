"""Segredos no cofre do sistema (no Windows, o Gerenciador de Credenciais), cifrados para a conta do usuário.

Nunca vão para arquivos do projeto, para o registro nem para o modelo; por isso não acompanham o projeto em
outro computador.
"""
from __future__ import annotations

from .sistema import cofre

META = "AgenteIA/MetaMarketingAPI"
guardar, ler, apagar = cofre.guardar, cofre.ler, cofre.apagar
