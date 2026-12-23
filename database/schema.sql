-- PostgreSQL. Для пустой схемы. Сгенерировано python -m database.export_schema

CREATE TABLE plans (
	id SERIAL NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	visits INTEGER NOT NULL, 
	days INTEGER NOT NULL, 
	price INTEGER NOT NULL, 
	active BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (price > 0 AND visits > 0 AND days > 0), 
	UNIQUE (name)
);

CREATE TABLE roles (
	name VARCHAR(16) NOT NULL, 
	PRIMARY KEY (name)
);

CREATE TABLE techniques (
	id SERIAL NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	description VARCHAR(320) NOT NULL, 
	duration INTEGER NOT NULL, 
	price INTEGER NOT NULL, 
	active BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (price > 0 AND duration BETWEEN 15 AND 120 AND duration % 15 = 0), 
	UNIQUE (name)
);

CREATE TABLE users (
	id SERIAL NOT NULL, 
	username VARCHAR(40) NOT NULL, 
	role VARCHAR(16) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	phone_encrypted BYTEA, 
	active BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (username), 
	FOREIGN KEY(role) REFERENCES roles (name)
);

CREATE INDEX ix_users_role ON users (role);

CREATE TABLE audit_events (
	id SERIAL NOT NULL, 
	user_id INTEGER, 
	action VARCHAR(64) NOT NULL, 
	object_id INTEGER, 
	outcome VARCHAR(20) NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_audit_events_created_at ON audit_events (created_at);

CREATE INDEX ix_audit_events_user_id ON audit_events (user_id);

CREATE TABLE contraindications (
	client_id INTEGER NOT NULL, 
	ciphertext BYTEA NOT NULL, 
	PRIMARY KEY (client_id), 
	FOREIGN KEY(client_id) REFERENCES users (id)
);

CREATE TABLE employees (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	name VARCHAR(60) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (user_id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE TABLE sessions (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	revoked_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	UNIQUE (token_hash)
);

CREATE INDEX ix_sessions_user_id ON sessions (user_id);

CREATE TABLE subscriptions (
	id SERIAL NOT NULL, 
	client_id INTEGER NOT NULL, 
	plan_id INTEGER NOT NULL, 
	price INTEGER NOT NULL, 
	purchased_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	remaining INTEGER NOT NULL, 
	reserved INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (price > 0 AND expires_at > purchased_at), 
	CHECK (reserved >= 0 AND remaining >= reserved), 
	UNIQUE (id, client_id), 
	FOREIGN KEY(client_id) REFERENCES users (id), 
	FOREIGN KEY(plan_id) REFERENCES plans (id)
);

CREATE INDEX ix_subscriptions_client_id ON subscriptions (client_id);

CREATE TABLE employee_techniques (
	employee_id INTEGER NOT NULL, 
	technique_id INTEGER NOT NULL, 
	PRIMARY KEY (employee_id, technique_id), 
	FOREIGN KEY(employee_id) REFERENCES employees (id), 
	FOREIGN KEY(technique_id) REFERENCES techniques (id)
);

CREATE TABLE shifts (
	id SERIAL NOT NULL, 
	employee_id INTEGER NOT NULL, 
	starts_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	ends_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (employee_id, starts_at), 
	CHECK (ends_at > starts_at), 
	FOREIGN KEY(employee_id) REFERENCES employees (id)
);

CREATE INDEX ix_shifts_starts_at ON shifts (starts_at);

CREATE TABLE appointments (
	id SERIAL NOT NULL, 
	client_id INTEGER NOT NULL, 
	shift_id INTEGER NOT NULL, 
	technique_id INTEGER NOT NULL, 
	starts_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	ends_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	price INTEGER NOT NULL, 
	subscription_id INTEGER, 
	status VARCHAR(16) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(subscription_id, client_id) REFERENCES subscriptions (id, client_id), 
	CHECK (price > 0 AND ends_at > starts_at), 
	CHECK (status IN ('booked','clarify','completed','cancelled')), 
	FOREIGN KEY(client_id) REFERENCES users (id), 
	FOREIGN KEY(shift_id) REFERENCES shifts (id), 
	FOREIGN KEY(technique_id) REFERENCES techniques (id)
);

CREATE INDEX ix_appointments_shift_id ON appointments (shift_id);

CREATE INDEX ix_appointments_starts_at ON appointments (starts_at);

CREATE INDEX ix_appointments_subscription_id ON appointments (subscription_id);

CREATE INDEX ix_appointments_technique_id ON appointments (technique_id);

CREATE INDEX ix_client_time ON appointments (client_id, starts_at);

CREATE UNIQUE INDEX uq_shift_active_time ON appointments (shift_id, starts_at) WHERE status <> 'cancelled';

CREATE TABLE subscription_events (
	id SERIAL NOT NULL, 
	subscription_id INTEGER NOT NULL, 
	appointment_id INTEGER, 
	action VARCHAR(20) NOT NULL, 
	delta INTEGER NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (appointment_id, action), 
	FOREIGN KEY(subscription_id) REFERENCES subscriptions (id), 
	FOREIGN KEY(appointment_id) REFERENCES appointments (id)
);

CREATE INDEX ix_subscription_events_subscription_id ON subscription_events (subscription_id);
