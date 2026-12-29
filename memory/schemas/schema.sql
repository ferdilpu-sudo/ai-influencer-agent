-- Dihasilkan dari src/database/models.py
CREATE TABLE account_snapshots (
	id SERIAL NOT NULL, 
	platform VARCHAR(16) NOT NULL, 
	captured_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	followers INTEGER NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE audit_log (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	action VARCHAR(64) NOT NULL, 
	detail JSON NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE decisions (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	kind VARCHAR(64) NOT NULL, 
	choice TEXT NOT NULL, 
	reason TEXT NOT NULL, 
	inputs JSON NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE experiments (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	variable TEXT NOT NULL, 
	arm_a TEXT NOT NULL, 
	arm_b TEXT NOT NULL, 
	hypothesis TEXT NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	result JSON NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE ideas (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	title TEXT NOT NULL, 
	hook TEXT NOT NULL, 
	angle TEXT NOT NULL, 
	pillar VARCHAR(128) NOT NULL, 
	format VARCHAR(16) NOT NULL, 
	trend TEXT NOT NULL, 
	scores JSON NOT NULL, 
	total FLOAT NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	reason TEXT NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE leases (
	name VARCHAR(64) NOT NULL, 
	holder VARCHAR(64) NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (name)
);

CREATE TABLE ledger (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	category VARCHAR(16) NOT NULL, 
	provider VARCHAR(64) NOT NULL, 
	note TEXT NOT NULL, 
	content_id INTEGER, 
	amount DOUBLE PRECISION NOT NULL, 
	estimate DOUBLE PRECISION NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE memory_items (
	id SERIAL NOT NULL, 
	category VARCHAR(32) NOT NULL, 
	key VARCHAR(128) NOT NULL, 
	version INTEGER NOT NULL, 
	value JSON NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (category, key, version)
);

CREATE TABLE research_reports (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	provider VARCHAR(64) NOT NULL, 
	data JSON NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE workflow_runs (
	id SERIAL NOT NULL, 
	workflow VARCHAR(64) NOT NULL, 
	started_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	finished_at TIMESTAMP WITH TIME ZONE, 
	status VARCHAR(16) NOT NULL, 
	steps JSON NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE contents (
	id SERIAL NOT NULL, 
	idea_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	pillar VARCHAR(128) NOT NULL, 
	format VARCHAR(16) NOT NULL, 
	brief JSON, 
	captions JSON, 
	media JSON NOT NULL, 
	qc JSON NOT NULL, 
	experiment_id INTEGER, 
	arm VARCHAR(1), 
	attempts INTEGER NOT NULL, 
	last_error TEXT NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(idea_id) REFERENCES ideas (id), 
	FOREIGN KEY(experiment_id) REFERENCES experiments (id)
);

CREATE TABLE assets (
	id SERIAL NOT NULL, 
	content_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	slot VARCHAR(32) NOT NULL, 
	kind VARCHAR(8) NOT NULL, 
	provider VARCHAR(64) NOT NULL, 
	prompt TEXT NOT NULL, 
	job_id TEXT, 
	ledger_id INTEGER, 
	path TEXT, 
	status VARCHAR(16) NOT NULL, 
	qc JSON NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(content_id) REFERENCES contents (id)
);

CREATE TABLE posts (
	id SERIAL NOT NULL, 
	content_id INTEGER NOT NULL, 
	platform VARCHAR(16) NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	due_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	handle TEXT, 
	remote_id TEXT, 
	url TEXT, 
	published_at TIMESTAMP WITH TIME ZONE, 
	attempts INTEGER NOT NULL, 
	error TEXT NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (content_id, platform), 
	FOREIGN KEY(content_id) REFERENCES contents (id)
);

CREATE TABLE metric_snapshots (
	id SERIAL NOT NULL, 
	post_id INTEGER NOT NULL, 
	captured_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	age_hours DOUBLE PRECISION NOT NULL, 
	views INTEGER, 
	reach INTEGER, 
	likes INTEGER, 
	comments INTEGER, 
	shares INTEGER, 
	saves INTEGER, 
	avg_watch_seconds DOUBLE PRECISION, 
	raw JSON NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(post_id) REFERENCES posts (id)
);

