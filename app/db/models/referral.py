from sqlalchemy import Column, MetaData, Table, Uuid

nvi_owned_tables = MetaData()

referrals = Table(
    "referrals",
    nvi_owned_tables,
    Column("id", Uuid, primary_key=True),
    Column("organization_id", Uuid, nullable=False),
)
