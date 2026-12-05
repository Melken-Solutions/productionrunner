ALTER TABLE productionrunner.shipping_rules DROP CONSTRAINT shipping_rules_method_check;
ALTER TABLE productionrunner.shipping_rules ADD CONSTRAINT shipping_rules_method_check CHECK(method IN ('parcel','fedex','ltl'));
ALTER TABLE productionrunner.shipping_plans DROP CONSTRAINT shipping_plans_method_check;
ALTER TABLE productionrunner.shipping_plans ADD CONSTRAINT shipping_plans_method_check CHECK(method IN ('parcel','fedex','ltl'));
ALTER TABLE productionrunner.shipping_loads DROP CONSTRAINT shipping_loads_method_check;
ALTER TABLE productionrunner.shipping_loads ADD CONSTRAINT shipping_loads_method_check CHECK(method IN ('parcel','fedex','ltl'));
