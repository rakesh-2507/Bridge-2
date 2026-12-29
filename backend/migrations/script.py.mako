"""${message}

${imports if imports else ""}

${down_revision | comma,n}
${up_revision}

def upgrade() -> None:
    ${upgrades if upgrades else "pass"}

def downgrade() -> None:
    ${downgrades if downgrades else "pass"}
