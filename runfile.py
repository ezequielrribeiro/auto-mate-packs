"""Runfile de exemplo do repositório de packs."""

from automate.run import series, task


@task
def maintenance():
    """Task de exemplo usada nos testes do /dev."""
    return True


@task
def default():
    """Task padrão (executada com /dev run)."""
    return series("maintenance")
