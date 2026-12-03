-- Sound sample: every table has a key, timestamps, indexed foreign keys and a partial soft-delete index.
CREATE TABLE organizations (
    id UUID PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE projects (
    id UUID PRIMARY KEY,
    organization_id UUID NOT NULL,
    name VARCHAR(200) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at TIMESTAMPTZ,
    FOREIGN KEY (organization_id) REFERENCES organizations(id)
);

CREATE INDEX idx_projects_organization_id ON projects (organization_id) WHERE deleted_at IS NULL;
CREATE INDEX idx_organizations_name ON organizations (name);
