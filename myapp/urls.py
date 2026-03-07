from django.urls import path

from myapp import views

urlpatterns=[
    path('LoginScreen/',views.LoginScreen),
    path('Logout/',views.Logout),
    path('AdminHome/',views.AdminHome),
    path('TutorialVideos/',views.TutorialVideos),
    path('UpdateTutorialVideo/<id>/',views.UpdateTutorialVideo),
    path('DeleteTutorialVideo/<id>/',views.DeleteTutorialVideo),
    path('Caretakers/',views.Caretakers),
    path('AcceptCareTaker/<id>/',views.AcceptCareTaker),
    path('RejectCareTaker/<id>/',views.RejectCareTaker),
    path('AdminViewComplaints/',views.AdminViewComplaints),
    path('ReplyComplaint/<id>/',views.ReplyComplaint),
    path('AdminViewDoubts/',views.AdminViewDoubts),
    path('ReplyDoubts/<id>/',views.ReplyDoubts),
    path('AdminViewFeedbacks/',views.AdminViewFeedbacks),
    path('AdminManageDevices/',views.AdminManageDevices),
    path('AddSmartDevice/',views.AddSmartDevice),
    path('AdminDeallocateDevice/<id>/',views.AdminDeallocateDevice),
    path('DeleteSmartDevice/<id>/',views.DeleteSmartDevice),

    path('FlutterLogin/',views.FlutterLogin),
    path('CareTakerRegistration/',views.CareTakerRegistration),
    path('CaretakerViewTutotrial/',views.CaretakerViewTutotrial),
    path('ViewProfile/',views.ViewProfile),
    path('UpdateProfile/',views.UpdateProfile),
    path('AskDoubt/',views.AskDoubt),
    path('ViewDoubts/',views.ViewDoubts),
    path('SendComplaint/',views.SendComplaint),
    path('ViewComplaints/',views.ViewComplaints),
    path('SendFeedback/',views.SendFeedback),
    path('ViewUserFeedbacks/',views.ViewUserFeedbacks),
    path('UserChangePassword/',views.UserChangePassword),
    path('ManagePatients/',views.ManagePatients),
    path('UpdatePatients/',views.UpdatePatients),
    path('ViewPatients/',views.ViewPatients),
    path('DeletePatients/',views.DeletePatients),
    path('PatientRequestDetect/',views.PatientRequestDetect),
    path('ViewPatientRequest/',views.ViewPatientRequest),
    path('UpdatePatientRequest/',views.UpdatePatientRequest),
    path('DeletePatientRequest/',views.DeletePatientRequest),
    path('PatientFrequentRequests/',views.PatientFrequentRequests),

    path('TriggerSOS/',views.TriggerSOS),
    path('CheckSOS/',views.CheckSOS),
    path('AcknowledgeSOS/',views.AcknowledgeSOS),
    path('CheckSOSAck/',views.CheckSOSAck),

    # Smart Device Endpoints
    path('AllocateDevice/',views.AllocateDevice),
    path('DeallocateDevice/',views.DeallocateDevice),
    path('GetDeviceAllocation/',views.GetDeviceAllocation),
    path('GetAvailableDevices/',views.GetAvailableDevices), # Needed for the Flutter app dropdown
]
