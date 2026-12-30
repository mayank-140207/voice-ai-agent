DROP TABLE IF EXISTS schedule, call_responses, waiting_list, visits, technicians, customers;
CREATE TABLE customers(id INT PRIMARY KEY, name TEXT, phone TEXT, do_not_call BOOLEAN DEFAULT FALSE);
CREATE TABLE technicians(id INT PRIMARY KEY, name TEXT);
CREATE TABLE visits(id INT PRIMARY KEY, customer_id INT REFERENCES customers, appliance TEXT);
CREATE TABLE waiting_list(visit_id INT PRIMARY KEY REFERENCES visits, priority INT);
CREATE TABLE call_responses(id SERIAL PRIMARY KEY, visit_id INT REFERENCES visits, key TEXT,
  outcome TEXT, at TIMESTAMPTZ DEFAULT now());
CREATE TABLE schedule(
  visit_id INT PRIMARY KEY REFERENCES visits,
  technician_id INT NOT NULL REFERENCES technicians,
  visit_date DATE NOT NULL DEFAULT CURRENT_DATE + 1,
  slot TEXT NOT NULL CHECK (slot IN ('09-11','11-13','14-16','16-18')),
  status TEXT NOT NULL CHECK (status IN ('tentative','confirmed')),
  reason TEXT,
  UNIQUE (technician_id, visit_date, slot));   -- no double booking

INSERT INTO technicians VALUES (1,'Ravi'),(2,'Imran'),(3,'Suresh');
INSERT INTO customers(id,name,phone)
  SELECT i,'Customer '||i,'+91-00000-000'||lpad(i::text,2,'0') FROM generate_series(1,14) i;
INSERT INTO visits SELECT i,i,(ARRAY['AC','Fridge','Washing machine','Geyser'])[1+i%4]
  FROM generate_series(1,14) i;
INSERT INTO waiting_list SELECT i,i-10 FROM generate_series(11,14) i;
-- 10 booked visits: slot 09-11 is deliberately full
INSERT INTO schedule(visit_id,technician_id,slot,status) VALUES
 (1,1,'09-11','tentative'),(2,2,'09-11','tentative'),(3,3,'09-11','tentative'),
 (4,1,'11-13','tentative'),(5,2,'11-13','tentative'),(6,3,'11-13','tentative'),
 (7,1,'14-16','tentative'),(8,2,'14-16','tentative'),(9,3,'14-16','tentative'),
 (10,1,'16-18','tentative');
