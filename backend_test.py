#!/usr/bin/env python3
"""
Backend API Testing for PodoclinicAM
Tests all endpoints including authentication, products, appointments, reviews, and admin functionality
"""

import requests
import sys
import json
from datetime import datetime, timedelta
from typing import Dict, Any, Optional

class PodoclinicAPITester:
    def __init__(self, base_url: str = "https://health-foot-app.preview.emergentagent.com"):
        self.base_url = base_url
        self.token = None
        self.tests_run = 0
        self.tests_passed = 0
        self.failed_tests = []
        self.session = requests.Session()
        
    def log_result(self, test_name: str, success: bool, details: str = ""):
        """Log test result"""
        self.tests_run += 1
        if success:
            self.tests_passed += 1
            print(f"✅ {test_name} - PASSED")
        else:
            self.failed_tests.append({"test": test_name, "details": details})
            print(f"❌ {test_name} - FAILED: {details}")
        
    def make_request(self, method: str, endpoint: str, data: Optional[Dict] = None, 
                    expected_status: int = 200, files: Optional[Dict] = None) -> tuple[bool, Dict]:
        """Make HTTP request and validate response"""
        url = f"{self.base_url}/api/{endpoint.lstrip('/')}"
        headers = {'Content-Type': 'application/json'}
        
        if self.token:
            headers['Authorization'] = f'Bearer {self.token}'
            
        if files:
            headers.pop('Content-Type', None)  # Let requests set it for multipart
            
        try:
            if method.upper() == 'GET':
                response = self.session.get(url, headers=headers)
            elif method.upper() == 'POST':
                if files:
                    response = self.session.post(url, headers={k: v for k, v in headers.items() if k != 'Content-Type'}, files=files, data=data)
                else:
                    response = self.session.post(url, headers=headers, json=data)
            elif method.upper() == 'PUT':
                response = self.session.put(url, headers=headers, json=data)
            elif method.upper() == 'DELETE':
                response = self.session.delete(url, headers=headers)
            else:
                return False, {"error": f"Unsupported method: {method}"}
                
            success = response.status_code == expected_status
            try:
                response_data = response.json() if response.content else {}
            except:
                response_data = {"raw_response": response.text}
                
            if not success:
                response_data["status_code"] = response.status_code
                response_data["expected_status"] = expected_status
                
            return success, response_data
            
        except Exception as e:
            return False, {"error": str(e)}

    def test_root_endpoint(self):
        """Test API root endpoint"""
        success, data = self.make_request('GET', '/')
        self.log_result("API Root Endpoint", success and "PodoclinicAM API" in str(data))
        return success

    def test_admin_login(self):
        """Test admin login with correct credentials"""
        login_data = {
            "email": "admin@podoclinicam.com",
            "password": "PodoAdmin2024!"
        }
        success, data = self.make_request('POST', '/auth/login', login_data)
        
        if success and 'token' in data and data.get('role') == 'admin':
            self.token = data['token']
            self.log_result("Admin Login", True)
            return True
        else:
            self.log_result("Admin Login", False, f"Response: {data}")
            return False

    def test_admin_login_invalid(self):
        """Test admin login with invalid credentials"""
        login_data = {
            "email": "admin@podoclinicam.com",
            "password": "wrongpassword"
        }
        success, data = self.make_request('POST', '/auth/login', login_data, expected_status=401)
        self.log_result("Admin Login Invalid Credentials", success)
        return success

    def test_get_current_user(self):
        """Test getting current user info"""
        if not self.token:
            self.log_result("Get Current User", False, "No token available")
            return False
            
        success, data = self.make_request('GET', '/auth/me')
        valid_response = success and data.get('role') == 'admin' and data.get('email') == 'admin@podoclinicam.com'
        self.log_result("Get Current User", valid_response)
        return valid_response

    def test_admin_stats(self):
        """Test admin stats endpoint"""
        if not self.token:
            self.log_result("Admin Stats", False, "No token available")
            return False
            
        success, data = self.make_request('GET', '/admin/stats')
        valid_response = success and 'appointments' in data and 'products' in data and 'reviews' in data
        self.log_result("Admin Stats", valid_response)
        return valid_response

    def test_clinic_info(self):
        """Test clinic info endpoint"""
        success, data = self.make_request('GET', '/clinic-info')
        valid_response = success and 'name' in data and 'address' in data
        self.log_result("Clinic Info", valid_response)
        return valid_response

    def test_schedule_config(self):
        """Test schedule configuration endpoint"""
        success, data = self.make_request('GET', '/schedule')
        valid_response = success and 'opening_time' in data and 'working_days' in data
        self.log_result("Schedule Config", valid_response)
        return valid_response

    def test_products_public(self):
        """Test public products endpoint"""
        success, data = self.make_request('GET', '/products')
        valid_response = success and isinstance(data, list)
        self.log_result("Public Products", valid_response)
        return valid_response, data

    def test_create_product(self):
        """Test creating a product (admin only)"""
        if not self.token:
            self.log_result("Create Product", False, "No token available")
            return False, None
            
        product_data = {
            "name": "Test Podiatry Service",
            "description": "Test service for automated testing",
            "price": 150.00,
            "category": "test",
            "is_active": True
        }
        
        success, data = self.make_request('POST', '/admin/products', product_data, expected_status=200)
        valid_response = success and 'id' in data and data.get('name') == product_data['name']
        self.log_result("Create Product", valid_response)
        return valid_response, data.get('id') if valid_response else None

    def test_update_product(self, product_id: str):
        """Test updating a product"""
        if not self.token or not product_id:
            self.log_result("Update Product", False, "No token or product ID available")
            return False
            
        update_data = {
            "name": "Updated Test Service",
            "price": 200.00
        }
        
        success, data = self.make_request('PUT', f'/admin/products/{product_id}', update_data)
        valid_response = success and data.get('name') == update_data['name']
        self.log_result("Update Product", valid_response)
        return valid_response

    def test_delete_product(self, product_id: str):
        """Test deleting a product"""
        if not self.token or not product_id:
            self.log_result("Delete Product", False, "No token or product ID available")
            return False
            
        success, data = self.make_request('DELETE', f'/admin/products/{product_id}')
        self.log_result("Delete Product", success)
        return success

    def test_available_slots(self):
        """Test available time slots endpoint"""
        tomorrow = (datetime.now() + timedelta(days=1)).strftime('%Y-%m-%d')
        success, data = self.make_request('GET', f'/available-slots?date={tomorrow}')
        valid_response = success and 'available' in data
        self.log_result("Available Slots", valid_response)
        return valid_response

    def test_create_appointment(self):
        """Test creating an appointment"""
        tomorrow = (datetime.now() + timedelta(days=1)).strftime('%Y-%m-%d')
        
        appointment_data = {
            "patient_name": "Test Patient",
            "patient_email": "test@example.com",
            "patient_phone": "+52 1 555 123 4567",
            "date": tomorrow,
            "time": "10:00",
            "reason": "Test appointment",
            "notes": "Automated test"
        }
        
        success, data = self.make_request('POST', '/appointments', appointment_data, expected_status=200)
        valid_response = success and 'id' in data and data.get('status') == 'pending'
        self.log_result("Create Appointment", valid_response)
        return valid_response, data.get('id') if valid_response else None

    def test_get_appointments_admin(self):
        """Test getting appointments (admin only)"""
        if not self.token:
            self.log_result("Get Appointments Admin", False, "No token available")
            return False
            
        success, data = self.make_request('GET', '/appointments')
        valid_response = success and isinstance(data, list)
        self.log_result("Get Appointments Admin", valid_response)
        return valid_response

    def test_update_appointment(self, appointment_id: str):
        """Test updating appointment status"""
        if not self.token or not appointment_id:
            self.log_result("Update Appointment", False, "No token or appointment ID available")
            return False
            
        update_data = {"status": "confirmed"}
        success, data = self.make_request('PUT', f'/admin/appointments/{appointment_id}', update_data)
        valid_response = success and data.get('status') == 'confirmed'
        self.log_result("Update Appointment", valid_response)
        return valid_response

    def test_create_review(self):
        """Test creating a review"""
        review_data = {
            "patient_name": "Test Reviewer",
            "patient_email": "reviewer@example.com",
            "rating": 5,
            "comment": "Excellent service! Very professional and caring."
        }
        
        success, data = self.make_request('POST', '/reviews', review_data, expected_status=200)
        valid_response = success and 'id' in data and data.get('status') == 'pending'
        self.log_result("Create Review", valid_response)
        return valid_response, data.get('id') if valid_response else None

    def test_get_reviews_public(self):
        """Test getting public reviews"""
        success, data = self.make_request('GET', '/reviews')
        valid_response = success and isinstance(data, list)
        self.log_result("Get Reviews Public", valid_response)
        return valid_response

    def test_get_reviews_admin(self):
        """Test getting all reviews (admin only)"""
        if not self.token:
            self.log_result("Get Reviews Admin", False, "No token available")
            return False
            
        success, data = self.make_request('GET', '/admin/reviews')
        valid_response = success and isinstance(data, list)
        self.log_result("Get Reviews Admin", valid_response)
        return valid_response

    def test_update_review(self, review_id: str):
        """Test updating review status"""
        if not self.token or not review_id:
            self.log_result("Update Review", False, "No token or review ID available")
            return False
            
        update_data = {"status": "approved"}
        success, data = self.make_request('PUT', f'/admin/reviews/{review_id}', update_data)
        valid_response = success and data.get('status') == 'approved'
        self.log_result("Update Review", valid_response)
        return valid_response

    def test_calendar_exceptions(self):
        """Test calendar exceptions endpoint"""
        success, data = self.make_request('GET', '/calendar-exceptions')
        valid_response = success and isinstance(data, list)
        self.log_result("Calendar Exceptions", valid_response)
        return valid_response

    def test_logout(self):
        """Test logout endpoint"""
        success, data = self.make_request('POST', '/auth/logout')
        self.log_result("Logout", success)
        return success

    def run_all_tests(self):
        """Run comprehensive test suite"""
        print("🚀 Starting PodoclinicAM API Tests...")
        print("=" * 50)
        
        # Basic connectivity
        self.test_root_endpoint()
        
        # Authentication tests
        self.test_admin_login_invalid()
        if not self.test_admin_login():
            print("❌ Cannot proceed without admin login")
            return self.get_summary()
            
        self.test_get_current_user()
        
        # Admin endpoints
        self.test_admin_stats()
        
        # Public endpoints
        self.test_clinic_info()
        self.test_schedule_config()
        
        # Products workflow
        products_success, products = self.test_products_public()
        product_success, product_id = self.test_create_product()
        if product_id:
            self.test_update_product(product_id)
            self.test_delete_product(product_id)
        
        # Appointments workflow
        self.test_available_slots()
        appointment_success, appointment_id = self.test_create_appointment()
        self.test_get_appointments_admin()
        if appointment_id:
            self.test_update_appointment(appointment_id)
        
        # Reviews workflow
        self.test_get_reviews_public()
        review_success, review_id = self.test_create_review()
        self.test_get_reviews_admin()
        if review_id:
            self.test_update_review(review_id)
        
        # Calendar
        self.test_calendar_exceptions()
        
        # Cleanup
        self.test_logout()
        
        return self.get_summary()

    def get_summary(self):
        """Get test summary"""
        print("\n" + "=" * 50)
        print(f"📊 Test Summary: {self.tests_passed}/{self.tests_run} passed")
        
        if self.failed_tests:
            print("\n❌ Failed Tests:")
            for failure in self.failed_tests:
                print(f"  - {failure['test']}: {failure['details']}")
        
        success_rate = (self.tests_passed / self.tests_run * 100) if self.tests_run > 0 else 0
        print(f"\n✨ Success Rate: {success_rate:.1f}%")
        
        return {
            "total_tests": self.tests_run,
            "passed_tests": self.tests_passed,
            "failed_tests": len(self.failed_tests),
            "success_rate": success_rate,
            "failures": self.failed_tests
        }

def main():
    """Main test execution"""
    tester = PodoclinicAPITester()
    summary = tester.run_all_tests()
    
    # Return appropriate exit code
    return 0 if summary["failed_tests"] == 0 else 1

if __name__ == "__main__":
    sys.exit(main())